"""Musical key with Essentia's KeyExtractor, written in Camelot notation for DJs.

The "edma" profile was made for electronic dance music (Faraldo et al., 2016). Week 5
compares it with other profiles on the GiantSteps key dataset.
"""

import re
from dataclasses import dataclass

import numpy as np

# The Camelot wheel: neighbours (one number up or down, or the same number with the other
# letter) mix in key. A = minor, B = major.
CAMELOT = {
    "Ab minor": "1A", "Eb minor": "2A", "Bb minor": "3A", "F minor": "4A",
    "C minor": "5A", "G minor": "6A", "D minor": "7A", "A minor": "8A",
    "E minor": "9A", "B minor": "10A", "F# minor": "11A", "Db minor": "12A",
    "B major": "1B", "F# major": "2B", "Db major": "3B", "Ab major": "4B",
    "Eb major": "5B", "Bb major": "6B", "F major": "7B", "C major": "8B",
    "G major": "9B", "D major": "10B", "A major": "11B", "E major": "12B",
}  # fmt: skip
SAME_NOTE = {"C#": "Db", "D#": "Eb", "G#": "Ab", "A#": "Bb", "Gb": "F#", "Cb": "B"}


@dataclass
class Key:
    key: str  # e.g. "A minor"
    camelot: str  # e.g. "8A"
    confidence: float  # Essentia's key strength, 0..1


def to_camelot(text: str) -> str:
    """Accepts "8A", "A minor", "Am", "F♯m", "G#m/Abm", "Db major" or "C", returns Camelot."""
    name = text.split("/")[0].strip().replace("♯", "#").replace("♭", "b")
    if re.fullmatch(r"(1[0-2]|[1-9])[ABab]", name):
        return name.upper()
    m = re.fullmatch(r"([A-Ga-g][#b]?)\s*(m|(?i:major|minor|maj|min))?", name)
    if not m:
        raise ValueError(f"unknown key: {text!r}")
    note = m.group(1)[0].upper() + m.group(1)[1:]
    note = SAME_NOTE.get(note, note)
    scale = "minor" if (m.group(2) or "").lower() in ("minor", "min", "m") else "major"
    if f"{note} {scale}" not in CAMELOT:
        raise ValueError(f"unknown key: {text!r}")
    return CAMELOT[f"{note} {scale}"]


def camelot_distance(a: str, b: str) -> int:
    """Steps around the wheel, plus one for switching between minor and major."""
    na, nb = int(a[:-1]), int(b[:-1])
    around = abs(na - nb) % 12
    return min(around, 12 - around) + (a[-1] != b[-1])


def detect_key(mono: np.ndarray, sr: int) -> Key:
    import essentia.standard as es

    extractor = es.KeyExtractor(profileType="edma", sampleRate=sr)
    note, scale, strength = extractor(mono.astype(np.float32))
    name = f"{SAME_NOTE.get(note, note)} {scale}"
    return Key(key=name, camelot=CAMELOT[name], confidence=float(strength))
