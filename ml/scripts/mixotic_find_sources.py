"""Find the original CC tracks that a Mixotic mix plays, on the Internet Archive.

Mixotic mixes are built from netlabel releases, and many netlabels are archived in the
Internet Archive's "netlabels" collection. For each playlist entry this script searches that
collection by artist, lists the MP3s of the candidate releases and picks the file whose title
best matches. Every match gets a score; matches below the threshold are left for a manual
check. Optionally downloads the matched files.

Output (in git): ml/data/manifests/mixotic_sources.csv
Audio (gitignored): data/mixotic/tracks/<mix number>/

Usage (from backend/):
    uv run python ../ml/scripts/mixotic_find_sources.py --mixes 1-10
    uv run python ../ml/scripts/mixotic_find_sources.py --mixes 1-10 --download
"""

import argparse
import json
import re
import time
import unicodedata
from urllib.parse import quote

from _common import (
    DATA,
    MANIFESTS,
    client,
    download,
    get_json,
    parse_range,
    read_csv,
    safe_name,
    write_csv,
    write_text,
)

SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata/{}"
FILE = "https://archive.org/download/{}/{}"
MIN_SCORE = 0.6
MAX_ITEMS = 20  # candidate releases to open per track (metadata is cached)
CACHE = DATA / "mixotic" / "ia_cache"
STOP = {"the", "a", "an", "and", "feat", "ft", "vs", "mix", "original", "mp3", "remix", "edit"}


def norm_tokens(text: str) -> set[str]:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"\.(mp3|ogg|flac)$", "", text)
    # Pure numbers (track numbers, catalogue numbers) say nothing about which song it is.
    return {t for t in re.split(r"[^a-z0-9]+", text) if t and t not in STOP and not t.isdigit()}


def title_score(file_title: str, entry_text: str, ignore: set[str] = frozenset()) -> float:
    """Share of the file title's words that appear in the playlist entry."""
    ft = norm_tokens(file_title) - ignore
    et = norm_tokens(entry_text)
    return len(ft & et) / len(ft) if ft else 0.0


def cached_json(http, key: str, url: str, params: dict | None = None) -> dict:
    path = CACHE / f"{safe_name(key, 120)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    data = get_json(http, url, params)
    write_text(path, json.dumps(data))
    time.sleep(0.3)
    return data


def _search(http, key: str, q: str) -> list[dict]:
    params = {
        "q": f"collection:(netlabels) AND mediatype:(audio) AND ({q})",
        "fl[]": ["identifier", "title", "creator", "licenseurl"],
        "rows": 50,
        "output": "json",
    }
    return cached_json(http, key, SEARCH, params).get("response", {}).get("docs", [])


def first_artist(artist: str) -> str:
    return re.split(r"\s+(?:vs\.?|and|&|feat\.?|ft\.?|meets|pres\.?)\s+", artist, flags=re.I)[0]


def guess_title(entry: dict) -> str:
    """Title words of the entry, without a trailing label name and catalogue number."""
    words = entry["title_and_label"].split()
    while words and (words[-1].isdigit() or re.fullmatch(r"[A-Za-z]{1,6}-?\d{2,4}", words[-1])):
        words.pop()
    # The label name sits right before the catalogue number; drop one word of it.
    if len(words) > 2:
        words = words[:-1]
    return " ".join(words[:5])


def search_items(http, entry: dict) -> list[dict]:
    """Several searches, from strict to loose, merged. Each is cached."""
    artist = entry["artist"]
    main = first_artist(artist)
    title = re.sub(r'["()]', " ", guess_title(entry)).strip()
    queries = [
        (f"search_{artist}", f'creator:("{artist}")'),
        (f"search_any_{main}", f'"{main}"'),  # artist anywhere: creator, title, description
    ]
    if title:  # the track title often appears in a release's description or tracklist
        queries.append((f"search_title_{title}", f'"{title}"'))
    seen, docs = set(), []
    for key, q in queries:
        for d in _search(http, key, q):
            if d["identifier"] not in seen:
                seen.add(d["identifier"])
                docs.append(d)
    return docs


def best_file(http, items: list[dict], entry: dict) -> dict | None:
    text = f"{entry['artist']} {entry['title_and_label']}"
    artist_words = norm_tokens(entry["artist"])
    best = None
    # Open the releases that look most related first (artist or title words in their title).
    items = sorted(items, key=lambda d: -title_score(str(d.get("title", "")), text))[:MAX_ITEMS]
    for item in items:
        ident = item["identifier"]
        meta = cached_json(http, f"meta_{ident}", META.format(ident))
        ignore = norm_tokens(ident)  # file names often start with the release id
        for f in meta.get("files", []):
            fmt = f.get("format", "").lower()
            if "mp3" not in fmt and "ogg" not in fmt:
                continue
            ftitle = f.get("title") or f["name"].rsplit("/", 1)[-1]
            # Score against artist + title, so "01 - Artist - Song.mp3" can reach 1.0, but
            # require at least one matching word that is not part of the artist name.
            words = norm_tokens(ftitle) - ignore
            if not (words - artist_words) & norm_tokens(entry["title_and_label"]):
                continue
            score = title_score(ftitle, text, ignore)
            if f.get("source") != "original":
                score -= 0.01  # prefer the original upload when both match
            if best is None or score > best["score"]:
                licence = item.get("licenseurl") or meta.get("metadata", {}).get("licenseurl", "")
                best = {
                    "score": round(score, 2),
                    "ia_identifier": ident,
                    "ia_file": f["name"],
                    "ia_title": ftitle,
                    "licence_url": licence if isinstance(licence, str) else licence[0],
                }
    return best


def track_path(mix_number: str, position: str, title: str):
    name = f"{int(position):02d}_{safe_name(title)}.mp3"
    return DATA / "mixotic" / "tracks" / f"{int(mix_number):03d}" / name


def download_from_csv(wanted: set[int]) -> None:
    path = MANIFESTS / "mixotic_sources.csv"
    rows = read_csv(path)
    with client() as http:
        for r in rows:
            if int(r["mix_number"]) in wanted and r["status"] == "found" and r["ia_identifier"]:
                dest = track_path(r["mix_number"], r["position"], r["ia_title"] or r["ia_file"])
                download(http, FILE.format(r["ia_identifier"], quote(r["ia_file"])), dest)
                r["file"] = str(dest.relative_to(DATA.parent))
    write_csv(path, rows)
    print("Downloaded the 'found' rows.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--mixes", required=True, help="mix numbers, e.g. 1-10")
    ap.add_argument("--download", action="store_true", help="download matched tracks")
    ap.add_argument(
        "--download-only",
        action="store_true",
        help="skip the search; download the 'found' rows of mixotic_sources.csv",
    )
    args = ap.parse_args()
    if args.download_only:
        download_from_csv(set(parse_range(args.mixes)))
        return

    wanted = set(parse_range(args.mixes))
    entries = [
        e for e in read_csv(MANIFESTS / "mixotic_tracklists.csv") if int(e["mix_number"]) in wanted
    ]
    if not entries:
        raise SystemExit("No playlist entries. Run mixotic_survey.py first.")

    rows = []
    with client() as http:
        for e in entries:
            items = search_items(http, e) if e["artist"] else []
            match = best_file(http, items, e) if items else None
            ok = bool(match and match["score"] >= MIN_SCORE)
            row = {
                "mix_number": e["mix_number"],
                "position": e["position"],
                "artist": e["artist"],
                "title_and_label": e["title_and_label"],
                "status": "found" if ok else ("weak" if match else "missing"),
                **(match or {}),
                "file": "",
            }
            if ok:
                dest = track_path(e["mix_number"], e["position"], match["ia_title"])
                if args.download:
                    url = FILE.format(match["ia_identifier"], quote(match["ia_file"]))
                    download(http, url, dest)
                # Also without --download: the other scripts find the audio by this column.
                row["file"] = str(dest.relative_to(DATA.parent))
            rows.append(row)
            where = f"{e['mix_number']:>3}/{e['position']:>2}"
            print(f"  {where} {row['status']:7s} {e['artist'][:30]}")

    # One file can't be two different playlist entries: keep the best-scoring one.
    best_for_file: dict[tuple, dict] = {}
    for r in rows:
        if r["status"] == "found":
            key = (r["mix_number"], r["ia_identifier"], r["ia_file"])
            other = best_for_file.get(key)
            if other is None or float(r["score"]) > float(other["score"]):
                if other is not None:
                    other["status"] = "duplicate"
                best_for_file[key] = r
            else:
                r["status"] = "duplicate"

    fields = [
        "mix_number", "position", "artist", "title_and_label", "status", "score",
        "ia_identifier", "ia_file", "ia_title", "licence_url", "file",
    ]  # fmt: skip
    out = MANIFESTS / "mixotic_sources.csv"
    if out.exists():  # keep rows (and manual fixes) of mixes not searched this time
        rows = [r for r in read_csv(out) if int(r["mix_number"]) not in wanted] + rows
        rows.sort(key=lambda r: (int(r["mix_number"]), int(r["position"])))
    write_csv(out, rows, fields)
    rows = [r for r in rows if int(r["mix_number"]) in wanted]
    found = sum(r["status"] == "found" for r in rows)
    print(f"Found {found}/{len(rows)} source tracks ({found / len(rows):.0%}).")
    print("Check 'weak' rows by hand: fix ia_identifier/ia_file and set status to found.")
    print("'duplicate' means the same file was matched to another entry with a better score.")


if __name__ == "__main__":
    main()
