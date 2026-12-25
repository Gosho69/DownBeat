"""Download a genre-balanced set of Creative Commons tracks from Jamendo.

The first run chooses the tracks and writes the manifest. Later runs only download what is
missing from it: the most popular tracks change every day, and the splits, analyses and training
clips belong to these ones. To choose new tracks, delete the manifest first.

Needs a free client id from https://devportal.jamendo.com in .env as JAMENDO_CLIENT_ID.
Audio goes to data/audio/jamendo/ (gitignored). The manifest goes to ml/data/manifests/
(in git), next to a local credits list. No-Derivatives (ND) tracks are skipped: transitions are
derivatives, so ND music can't be used.

Usage (from backend/):
    uv run python ../ml/scripts/jamendo_download.py
    uv run python ../ml/scripts/jamendo_download.py --per-group 80 --no-audio   # manifest only
"""

import argparse
import os
import time

from _common import DATA, MANIFESTS, ROOT, client, download, get_json, read_csv, write_csv
from dotenv import load_dotenv

API = "https://api.jamendo.com/v3.0/tracks/"

# Each group is filled from its Jamendo tags in order.
# Jamendo has no reggaeton tag, so "latin" plus "reggae" is the closest proxy. The tempo
# filter for reggae (about 88 to 100 BPM) runs later, after beat tracking.
GROUPS: dict[str, list[str]] = {
    "latin": ["latin", "reggae"],
    "rnb": ["rnb", "soul"],
    "hiphop": ["hiphop", "rap"],
    "pop": ["pop"],
    "edm": ["house", "techno", "deephouse", "trance"],
}
MAX_PER_ARTIST = 3  # spread the set over many artists so artist-grouped splits work
MIN_S, MAX_S = 120, 480  # skip intros, sketches and hour-long tracks

MANIFEST = MANIFESTS / "jamendo_tracks.csv"
FIELDS = [
    "jamendo_id", "genre_group", "query_tag", "name", "artist_id", "artist_name",
    "album_name", "duration_s", "licence_url", "genres", "vocalinstrumental", "speed",
    "share_url", "file",
]  # fmt: skip


def fetch(http, client_id: str, params: dict) -> list[dict]:
    params = {"client_id": client_id, "format": "json", "audiodlformat": "mp32"} | params
    data = get_json(http, API, params)
    status = data.get("headers", {}).get("status")
    if status != "success":
        raise SystemExit(f"Jamendo API error: {data.get('headers')}")
    return data.get("results", [])


def fetch_tag(http, client_id: str, tag: str, offset: int) -> list[dict]:
    params = {
        "limit": 200,
        "offset": offset,
        "tags": tag,
        "include": "musicinfo licenses",
        "ccnd": "false",
        "order": "popularity_total",
        "durationbetween": f"{MIN_S}_{MAX_S}",
    }
    return fetch(http, client_id, params)


def usable(track: dict) -> bool:
    licence = track.get("license_ccurl", "")
    return (
        bool(track.get("audiodownload_allowed"))
        and bool(track.get("audiodownload"))
        and "-nd" not in licence
        and "creativecommons.org" in licence
    )


def collect(http, client_id: str, per_group: int) -> list[dict]:
    seen_ids: set[str] = set()
    rows: list[dict] = []
    for group, tags in GROUPS.items():
        picked: list[dict] = []
        per_artist: dict[str, int] = {}
        for tag in tags:
            offset = 0
            while len(picked) < per_group and offset < 2000:
                batch = fetch_tag(http, client_id, tag, offset)
                if not batch:
                    break
                for t in batch:
                    tid, aid = (
                        str(int(t["id"])),
                        str(t["artist_id"]),
                    )  # int: the id becomes a file name
                    if tid in seen_ids or not usable(t) or per_artist.get(aid, 0) >= MAX_PER_ARTIST:
                        continue
                    seen_ids.add(tid)
                    per_artist[aid] = per_artist.get(aid, 0) + 1
                    info = t.get("musicinfo") or {}
                    picked.append(
                        {
                            "jamendo_id": tid,
                            "genre_group": group,
                            "query_tag": tag,
                            "name": t["name"],
                            "artist_id": aid,
                            "artist_name": t["artist_name"],
                            "album_name": t.get("album_name", ""),
                            "duration_s": t["duration"],
                            "licence_url": t["license_ccurl"],
                            "genres": "|".join((info.get("tags") or {}).get("genres", [])),
                            "vocalinstrumental": info.get("vocalinstrumental", ""),
                            "speed": info.get("speed", ""),
                            "share_url": t["shareurl"],
                            "file": f"data/audio/jamendo/{tid}.mp3",
                        }
                    )
                    if len(picked) >= per_group:
                        break
                offset += 200
                time.sleep(0.5)
        print(f"{group:7s} {len(picked):4d} tracks from {len(per_artist)} artists")
        rows.extend(picked)
    return rows


def write_attribution(rows: list[dict]) -> None:
    lines = [
        "# Music credits (Jamendo)",
        "",
        "Music via [Jamendo](https://www.jamendo.com). All tracks are Creative Commons;",
        "the licence of each track is linked. Audio is not stored in this repository.",
        "",
    ]
    for r in sorted(rows, key=lambda r: (r["genre_group"], r["artist_name"].lower())):
        lines.append(
            f"- [{r['name']}]({r['share_url']}) by {r['artist_name']}, "
            f"[licence]({r['licence_url']})"
        )
    (MANIFESTS / "jamendo_attribution.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def download_audio(http, client_id: str, rows: list[dict]) -> None:
    for i, r in enumerate(rows, 1):
        dest = ROOT / r["file"]
        if not dest.exists():
            found = fetch(http, client_id, {"id": r["jamendo_id"]})
            if found and found[0].get("audiodownload_allowed") and found[0].get("audiodownload"):
                download(http, found[0]["audiodownload"], dest)
            else:
                print(f"    skipped (Jamendo no longer offers it): {r['jamendo_id']} {r['name']}")
            time.sleep(1.0)  # be gentle: the Jamendo terms ask apps not to bulk-cache
        if i % 25 == 0:
            print(f"  audio {i}/{len(rows)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--per-group", type=int, default=80, help="tracks per genre group (first run)")
    ap.add_argument("--no-audio", action="store_true", help="write the manifest only")
    args = ap.parse_args()

    load_dotenv(ROOT / ".env")
    client_id = os.environ.get("JAMENDO_CLIENT_ID", "")
    if not client_id:
        raise SystemExit("Set JAMENDO_CLIENT_ID in .env (free at https://devportal.jamendo.com)")

    with client() as http:
        if MANIFEST.exists():
            rows = read_csv(MANIFEST)
        else:
            rows = collect(http, client_id, args.per_group)
            write_csv(MANIFEST, rows, FIELDS)
        write_attribution(rows)
        print(f"Manifest: {len(rows)} tracks in {MANIFEST.relative_to(ROOT)}")
        if args.no_audio:
            return
        download_audio(http, client_id, rows)
    print(f"Audio in {DATA / 'audio' / 'jamendo'}")


if __name__ == "__main__":
    main()
