"""Survey the Mixotic netlabel DJ mixes on the Internet Archive, and download pilot mixes.

The archive item holds ~300 CC DJ mixes. Each MP3's comment tag holds the mix's playlist
(artist, title, label, catalogue number, label website) and the licence notice, so the
survey needs only the item's metadata, not the 34 GB of audio.

Outputs (in git, no audio):
    ml/data/manifests/mixotic_mixes.csv       one row per mix
    ml/data/manifests/mixotic_tracklists.csv  one row per listed track
Audio (gitignored): data/mixotic/mixes/

Usage (from backend/):
    uv run python ../ml/scripts/mixotic_survey.py
    uv run python ../ml/scripts/mixotic_survey.py --download 1-10
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from _common import DATA, MANIFESTS, ROOT, client, download, get_json, parse_range, write_csv

ITEM = "mixotic.net_202209"
META_URL = f"https://archive.org/metadata/{ITEM}"
FILE_URL = f"https://archive.org/download/{ITEM}/"

LICENCE_RE = re.compile(r"(?:CC|Creative Commons)?\s*((?:BY)(?:-(?:NC|ND|SA))*)\s*(\d\.\d)", re.I)
NUMBER_RE = re.compile(r"Mixotic_(\d{3})")
# Tracks look like "01 - Artist - Title Label 006 (www.label.com) 02 - ...".
ENTRY_RE = re.compile(r"(?:^|\s)(\d{1,3})\s*[-.)]\s+")
URL_RE = re.compile(r"\(((?:https?://)?(?:www\.)?[\w.-]+\.[a-z]{2,}[^\s)]*)\)\s*$", re.I)
CATNO_RE = re.compile(r"(\d{2,4})\s*$")  # catalogue number at the end, e.g. "Thinner 060"


def parse_licence(comment: str) -> str:
    m = LICENCE_RE.search(comment or "")
    return f"CC {m.group(1).upper()} {m.group(2)}" if m else ""


def parse_playlist(comment: str) -> list[dict]:
    """Split the playlist part of a comment into track entries."""
    if not comment:
        return []
    text = comment
    idx = text.lower().find("playlist")
    if idx >= 0:
        text = text[idx + len("playlist") :].lstrip(": \n")
    cut = re.search(r"(this mix is (?:free|licensed)|creative commons|attribution-)", text, re.I)
    if cut:
        text = text[: cut.start()]
    text = " ".join(text.split())

    marks = list(ENTRY_RE.finditer(text))
    entries = []
    expected = 1
    starts = []
    for m in marks:  # keep only numbers that count up 1, 2, 3 (ignores "Ex Site 006")
        if int(m.group(1)) == expected:
            starts.append(m)
            expected += 1
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        raw = text[m.end() : end].strip()
        artist, _, rest = raw.partition(" - ")
        url = ""
        um = URL_RE.search(rest)
        if um:
            url = um.group(1)
            rest = rest[: um.start()].strip()
        catno = ""
        cm = CATNO_RE.search(rest)
        if cm:
            catno = cm.group(1)
        entries.append(
            {
                "position": int(m.group(1)),
                "artist": artist.strip(),
                "title_and_label": rest,  # title, then label and catalogue number
                "catalogue_hint": catno,
                "label_url": url,
                "raw": raw,
            }
        )
    return entries


def survey(meta: dict) -> tuple[list[dict], list[dict]]:
    mixes, tracks = [], []
    for f in meta.get("files", []):
        if f.get("format") != "VBR MP3" or not f["name"].lower().endswith(".mp3"):
            continue
        m = NUMBER_RE.search(f["name"])
        if not m:
            continue
        number = int(m.group(1))
        comment = f.get("comment", "")
        if isinstance(comment, list):
            comment = " ".join(comment)
        playlist = parse_playlist(comment)
        mixes.append(
            {
                "number": number,
                "dj": f.get("artist") or f.get("creator", ""),
                "title": f.get("title", ""),
                "genre_tag": f.get("genre", ""),
                "length_min": round(float(f.get("length", 0) or 0) / 60, 1),
                "size_mb": round(int(f.get("size", 0) or 0) / 1e6, 1),
                "licence": parse_licence(comment),
                "n_tracks_listed": len(playlist),
                "file": Path(f["name"]).name,  # never a path, so it stays inside mixes/
            }
        )
        for e in playlist:
            tracks.append({"mix_number": number, **e})
    mixes.sort(key=lambda r: r["number"])
    tracks.sort(key=lambda r: (r["mix_number"], r["position"]))
    return mixes, tracks


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--download", default="", help="mix numbers to download, e.g. 1-10")
    ap.add_argument("--refresh", action="store_true", help="re-fetch the cached metadata")
    args = ap.parse_args()

    cache = DATA / "mixotic" / "metadata.json"
    with client() as http:
        if args.refresh or not cache.exists():
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(get_json(http, META_URL)), encoding="utf-8")
        meta = json.loads(cache.read_text(encoding="utf-8"))

        mixes, tracks = survey(meta)
        write_csv(MANIFESTS / "mixotic_mixes.csv", mixes)
        write_csv(MANIFESTS / "mixotic_tracklists.csv", tracks)

        with_list = sum(1 for m in mixes if m["n_tracks_listed"] >= 3)
        hours = sum(m["length_min"] for m in mixes) / 60
        print(f"Mixes: {len(mixes)} ({hours:.0f} h), with a playlist: {with_list}")
        print(f"Listed tracks: {len(tracks)} (about {len(tracks) - len(mixes)} transitions)")
        print("Licences:", dict(Counter(m["licence"] or "not found" for m in mixes)))
        print("Genre tags:", Counter(m["genre_tag"] for m in mixes).most_common(10))

        if args.download:
            wanted = set(parse_range(args.download))
            for m in mixes:
                if m["number"] in wanted:
                    dest = DATA / "mixotic" / "mixes" / m["file"]
                    print(f"  mix {m['number']:03d} ({m['size_mb']} MB)")
                    download(http, FILE_URL + m["file"], dest, max_mb=2000)  # mixes reach 800 MB
            print(f"Mixes in {(DATA / 'mixotic' / 'mixes').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
