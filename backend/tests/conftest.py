import pytest

from downbeat.analysis import Analysis
from downbeat.analysis.sections import Section

SONG = (("intro", 16), ("chorus", 32), ("break", 16), ("chorus", 16), ("outro", 16))


@pytest.fixture
def track():
    """Makes the analysis of a track from its tempo, key and sections, without audio."""

    def make(bpm=120.0, camelot="8A", genre="edm", song=SONG, vocals=(), level=-20.0, **changes):
        n = sum(bars for _, bars in song)
        bar_s = 4 * 60 / bpm
        sections, first = [], 0
        for label, bars in song:
            sections.append(Section(label, first * bar_s, (first + bars) * bar_s, first, bars))
            first += bars
        # Softer drums outside verses and choruses, so the levels show where a section starts.
        soft = {i for s in sections if s.label in ("intro", "break", "outro")
                for i in range(s.first_bar, s.first_bar + s.n_bars)}  # fmt: skip
        fields = dict(
            file=f"{bpm:g}.mp3", duration_s=n * bar_s, genre_group=genre, bpm=bpm, offset_s=0.0,
            steady_tempo=True, grid_error_ms=0.0, octave_fix="none", downbeat_agreement=1.0,
            key="", camelot=camelot, key_confidence=1.0, lufs=-14.0, peak_db=0.0, beats=[],
            downbeats=[], bars=[i * bar_s for i in range(n)], phrases=[], sections=sections,
            bar_levels=[[level, level, level, -10.0 if i in vocals else -90.0,
                         level - 6 * (i in soft)] for i in range(n)],
        )  # fmt: skip
        return Analysis(**(fields | changes))

    return make
