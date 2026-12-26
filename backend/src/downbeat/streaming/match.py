"""Finds our track for a song from a playlist, with plain rules and no model.

Titles are written in many ways: "Song - Radio Edit" on Spotify is "Artist - Song (feat. B) [Radio
Edit].mp3" on the disk. So a title is first split into its plain name and its version. Then:

    exact    the same ISRC, the number that every recording has, and not another length
    strong   the same name and version, an artist in common, the length within 2 seconds
    check    the same name, but the reason says what is different or unknown
    none     everything else
"""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from itertools import dropwhile
from typing import Literal

from downbeat.analysis.audio import clean_isrc
from downbeat.streaming import Song

MAX_DIFFERENCE_S = 2
MAX_SAME_ISRC_S = 10  # an edit that a DJ made often still has the ISRC of the original

# A part in brackets or after a dash is a version if it has one of these words.
VERSION_WORDS = {
    *("mix", "remix", "rmx", "edit", "version", "dub", "live", "bootleg", "instrumental", "vip"),
    *("acoustic", "rework", "flip", "mashup", "extended", "radio", "club", "original", "demo"),
    *("acapella", "cut", "refix", "unplugged", "session", "slowed", "sped", "remaster"),
    *("remastered", "karaoke", "cover", "reprise", "piano", "orchestra", "orchestral", "strings"),
    *("clean", "mixed", "микс", "ремикс", "версия"),
}
# These say nothing about how the recording sounds: "Original Mix" is just the song, and "Extended
# Version" is the "Extended Mix".
EMPTY_WORDS = {
    *("mix", "version", "original", "main", "album", "official", "digital", "remaster"),
    *("remastered", "микс", "версия"),
}
# Parts that are left out if they have no version word: guests, and what video sites add.
GUEST_PART = re.compile(r"\s*(feat|ft|featuring|with)\b", re.IGNORECASE)
VIDEO_PART = re.compile(
    r"\s*(official|lyrics?|explicit|audio|video|visuali[sz]er|hd|hq|free download)\b", re.IGNORECASE
)
GUESTS = re.compile(r"(?<=\S)\s+(feat|ft|featuring)\b.*", re.IGNORECASE)
BRACKETS = re.compile(r"[(\[{]([^()\[\]{}]*)[)\]}]")  # without other brackets inside
DASH = re.compile(r"\s+[-–—]\s+")
TRACK_NUMBER = re.compile(r"^\d{1,3}(\s*[-.)]\s*|\s+)(?=\S)")
# Letters that Unicode doesn't see as a plain letter with an accent.
SPECIAL_LETTERS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ı": "i", "æ": "ae", "œ": "oe"})


@dataclass(frozen=True)
class File:
    """One of our tracks, as far as it matters here."""

    id: int
    title: str
    artist: str | None
    isrc: str | None
    duration_s: float | None


@dataclass(frozen=True)
class Match:
    kind: Literal["exact", "strong", "check", "none"]
    track_id: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Title:
    name: str  # simplified, without version and guests
    version: frozenset[str]  # the words that make it another recording, empty = the original
    version_text: str  # as it was written, for the reason


def find_matches(songs: list[Song], files: list[File]) -> list[Match]:
    """The best match for each song. Of equal ones the closest length wins, then the first file."""
    by_isrc, by_name = defaultdict(list), defaultdict(list)
    for file in files:
        if file.isrc:
            by_isrc[file.isrc].append(file)
        for title, artist in readings(file):
            if title.name:
                by_name[title.name].append((file, title, artist))
    return [find_match(song, by_isrc, by_name) for song in songs]


def find_match(song: Song, by_isrc: dict, by_name: dict) -> Match:
    def distance(file: File) -> float:
        return difference(song.duration_s, file.duration_s)

    found = []  # kind, file, and why the user should check it
    for file in by_isrc.get(clean_isrc(song.isrc), []):
        seconds = distance(file)
        edited = MAX_SAME_ISRC_S < seconds < float("inf")
        found.append(("exact", file, length_differs(seconds) if edited else None))
    wanted = split_title(song.title)
    for file, title, artist in by_name.get(wanted.name, []):
        if artist and song.artists and not shares_artist(song.artists, artist):
            continue
        found.append(("strong", file, what_differs(song, wanted, file, title, artist)))
    if not found:
        return Match("none")
    # First those without a reason, then those with the same ISRC, then the closest length.
    kind, file, reason = min(
        found, key=lambda one: (one[2] is not None, one[0] != "exact", distance(one[1]))
    )
    return Match("check" if reason else kind, file.id, reason)


def what_differs(
    song: Song, wanted: Title, file: File, title: Title, artist: str | None
) -> str | None:
    """Why the user should check this one, or None if everything is the same."""
    if title.version != wanted.version:
        if title.version:
            return f"Another version: {title.version_text}"
        return f"The playlist has another version: {wanted.version_text}"
    if not artist:
        return "The file names no artist"
    if not song.artists:
        return "The playlist names no artist"
    seconds = difference(song.duration_s, file.duration_s)
    if seconds == float("inf"):
        return "The length is not known"
    if seconds > MAX_DIFFERENCE_S:
        return length_differs(seconds)
    return None


def length_differs(seconds: float) -> str:
    return f"The length differs by {round(seconds) // 60}:{round(seconds) % 60:02}"


def difference(a: float | None, b: float | None) -> float:
    """Between two lengths. One that is missing counts as very far away."""
    return float("inf") if a is None or b is None else abs(a - b)


def readings(file: File) -> list[tuple[Title, str | None]]:
    """What the title of a file can mean, each with the artist. A song without tags has its file
    name as the title, like "01 - Artist - Title"."""
    text = file.title.replace("_", " ")
    found = []
    for form in dict.fromkeys((text, TRACK_NUMBER.sub("", text))):  # one if there is no number
        found.append((split_title(form), file.artist))
        left, *right = DASH.split(form, maxsplit=1)
        # With an artist, the part before the dash is only left out if it is that artist.
        if right and (not file.artist or shares_artist([left], file.artist)):
            found.append((split_title(right[0]), file.artist or left))
    return found


def split_title(text: str) -> Title:
    versions = []

    def keep_name(part: str) -> str:
        """Notes a version. Returns what belongs to the name."""
        guests = GUEST_PART.match(part)
        if has_version(part):
            words = part.split()
            if guests:  # "feat. B Radio Edit" is the "Radio Edit"
                words = dropwhile(lambda word: not has_version(word), words)
            versions.append(" ".join(words))
            return " "
        return " " if guests or VIDEO_PART.match(part) else f" {part} "

    before = None
    while text != before:  # from the inside out, for brackets in brackets
        before, text = text, BRACKETS.sub(lambda found: keep_name(found[1]), text)
    first, *rest = DASH.split(text)
    names = [first] + [keep_name(part) for part in rest]
    name = " ".join(GUESTS.sub(lambda found: keep_name(found[0]), part) for part in names)
    if not name.strip():  # the whole title is in brackets
        return Title(simplify(text) or simplify(" ".join(versions)), frozenset(), "")
    words = frozenset().union(*map(version_words, versions))
    return Title(simplify(name), words, ", ".join(filter(version_words, versions)))


def has_version(text: str) -> bool:
    return bool(VERSION_WORDS & set(simplify(text).split()))


def version_words(text: str) -> set[str]:
    words = set(simplify(text).split())
    if words & {"remaster", "remastered"}:  # "Remastered 2011" is the same recording
        words = {word for word in words if not re.fullmatch(r"\d{4}", word)}
    return words - EMPTY_WORDS


def simplify(text: str) -> str:
    """Lower case, without accents and punctuation: "Beyoncé – Déjà Vu!" is "beyonce deja vu"."""
    text = text.casefold().translate(SPECIAL_LETTERS)
    text = unicodedata.normalize("NFKD", text)  # é becomes e and a separate accent
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"['’‘`´]", "", text).replace("&", " and ")
    words = re.sub(r"[\W_]+", " ", text).strip()
    return words or "".join(text.split())  # a title can be only signs, like "÷" or "???"


def shares_artist(artists: list[str], text: str) -> bool:
    """Whether one of the artists is named in the text, like "B" in "A feat. B", or the other way
    round. So it doesn't matter how several artists are written."""
    whole = simplify(text).removeprefix("the ")
    for artist in artists:
        name = simplify(artist).removeprefix("the ")
        # Spaces around them, so only whole words count.
        if f" {name} " in f" {whole} " or f" {whole} " in f" {name} ":
            return True
    return False
