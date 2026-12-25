"""Shared helpers for the data scripts: paths, HTTP with retries, safe writing of files."""

import csv
import io
import os
import re
import shutil
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"  # gitignored: all audio and caches live here
MANIFESTS = ROOT / "ml" / "data" / "manifests"  # small CSVs that go in git
REPORTS = ROOT / "ml" / "reports"

USER_AGENT = "DownBeat-dataset-scripts/0.1 (student research project)"
MIN_FREE_GB = float(os.environ.get("MIN_FREE_GB", 4))  # stop downloading before the disk fills up


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60, follow_redirects=True)


def http_error(r: httpx.Response) -> RuntimeError:
    """An error without the query string, because that is where API keys are."""
    return RuntimeError(f"HTTP {r.status_code} from {r.url.copy_with(query=None)}")


def get_json(http: httpx.Client, url: str, params: dict | None = None, tries: int = 4) -> dict:
    """GET a JSON document, retrying on network errors and 5xx with backoff."""
    for attempt in range(tries):
        try:
            r = http.get(url, params=params)
            if r.is_success:
                return r.json()
            if r.status_code < 500:
                raise http_error(r)
        except httpx.TransportError:
            if attempt == tries - 1:
                raise
        time.sleep(2**attempt)
    raise http_error(r)


def download(http: httpx.Client, url: str, dest: Path, tries: int = 8, max_mb: int = 500) -> bool:
    """Stream a file to disk. Skips files that already exist. Returns True if downloaded.

    Network errors (timeouts, dropped connections) are retried with backoff, and a
    partial .part file is resumed with an HTTP Range request when the server allows it.
    An HTTP error (e.g. 404), a file over max_mb or a nearly full disk skips the file instead
    of stopping the run.
    """
    if dest.exists() and dest.stat().st_size > 0:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(dest.parent).free / 1e9
    if free_gb < MIN_FREE_GB:
        print(f"    skipped (only {free_gb:.1f} GB free): {dest.name}")
        return False
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(tries):
        have = tmp.stat().st_size if tmp.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with http.stream("GET", url, headers=headers) as r:
                if r.status_code == 416:  # .part already holds the whole file
                    break
                r.raise_for_status()
                mode = "ab" if have and r.status_code == 206 else "wb"
                with tmp.open(mode) as f:
                    for chunk in r.iter_bytes(1 << 16):
                        f.write(chunk)
                        if f.tell() > max_mb * 1e6:
                            break
            break
        except httpx.HTTPStatusError as e:
            print(f"    skipped (HTTP {e.response.status_code}): {url}")
            return False
        except httpx.TransportError as e:
            if attempt == tries - 1:
                raise
            wait = min(2 ** (attempt + 1), 60)
            print(f"    {type(e).__name__}, retry {attempt + 1}/{tries - 1} in {wait}s")
            time.sleep(wait)
    if tmp.stat().st_size > max_mb * 1e6:
        print(f"    skipped (larger than {max_mb} MB): {dest.name}")
        tmp.unlink()
        return False
    tmp.rename(dest)
    return True


def write_text(path: Path, text: str) -> None:
    """Write next to the file and rename, so a stop or a full disk never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    if not rows and not fields:
        raise ValueError(f"No rows for {path.name}, so it is left as it was")
    text = io.StringIO()
    w = csv.DictWriter(text, fieldnames=fields or list(rows[0]), extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    write_text(path, text.getvalue())


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:  # Excel puts a mark at the start
        header = f.readline()
        f.seek(0)
        # Numbers and Excel use semicolons where the comma is the decimal sign.
        semicolons = ";" in header and "," not in header
        return list(csv.DictReader(f, delimiter=";" if semicolons else ","))


def keep_old_sheet(sheet: Path, rows: list[dict], shown: list[str], answers: list[str]) -> None:
    """Copy a listening sheet before new rows replace it, if answers by ear would be lost.

    An answer is lost when no new row has the same values in the `shown` columns.
    """
    if not sheet.exists():
        return
    new = {tuple(r[f] for f in shown) for r in rows}
    lost = [
        r
        for r in read_csv(sheet)
        if any((r[f] or "").strip() not in ("", "-") for f in answers)
        and tuple(r.get(f) for f in shown) not in new
    ]
    if lost:
        n = 1
        while (old := sheet.with_name(f"{sheet.stem}_old{n}.csv")).exists():
            n += 1
        shutil.copy(sheet, old)
        print(f"{len(lost)} answered rows are not in the new sheet. The old one is now {old.name}")


def safe_name(text: str, max_len: int = 80) -> str:
    """Turn any title into a file-system-safe name."""
    text = re.sub(r"[^\w\-. ]+", "", text, flags=re.UNICODE).strip().replace(" ", "_")
    return text[:max_len] or "untitled"


def parse_range(spec: str) -> list[int]:
    """'1-3,7' -> [1, 2, 3, 7]."""
    out: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out
