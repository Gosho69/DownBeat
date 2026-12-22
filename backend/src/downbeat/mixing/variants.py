"""The five best transitions that are different enough from each other."""

from collections import Counter

from downbeat.analysis import Analysis
from downbeat.mixing.candidates import find_candidates
from downbeat.mixing.plan import BEATS_PER_BAR, MixPlan
from downbeat.mixing.rules import score_candidate
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import match_tempo
from downbeat.mixing.tutorial import write_tutorial

VARIANTS = 5
# With 5 variants these two limits mean at least 3 techniques and 2 mix points.
MAX_PER_TECHNIQUE = 2
MAX_PER_POINT = 3
MIN_BARS = 24  # three phrases, enough for two exits in A


class MixError(ValueError):
    """These two tracks can't be mixed."""


def build_variants(a: Analysis, b: Analysis) -> list[MixPlan]:
    for track in (a, b):
        if len(track.bars) < MIN_BARS:
            raise MixError(f"{track.file}: only {len(track.bars)} bars, need {MIN_BARS}")

    tempo = match_tempo(a, b)
    scored = [(c, *score_candidate(a, b, c, tempo)) for c in find_candidates(a, b, tempo)]
    scored.sort(key=lambda s: -s[1])

    plans = []
    techniques, points, used = Counter(), Counter(), set()
    for c, score, reasons in scored:
        point = (c.exit_bar, c.entry_bar)
        if (
            techniques[c.technique] == MAX_PER_TECHNIQUE
            or points[point] == MAX_PER_POINT
            or (c.technique, point) in used  # the same move, only longer or shorter
        ):
            continue
        techniques[c.technique] += 1
        points[point] += 1
        used.add((c.technique, point))

        technique = TECHNIQUES[c.technique]
        plan = MixPlan(
            a=a.file,
            b=b.file,
            technique=c.technique,
            exit_bar=c.exit_bar,
            entry_bar=c.entry_bar,
            length_bars=c.length_bars,
            b_rate=round(tempo.rate, 6),
            b_beats_per_beat=tempo.b_beats_per_beat,
            ramps=technique.ramps(c.length_bars * BEATS_PER_BAR),
            score=score,
            scored_by="b0",
            reasons=reasons,
            difficulty=technique.difficulty,
            tutorial=[],
        )
        plan.tutorial = write_tutorial(a, b, plan)
        plans.append(plan)
        if len(plans) == VARIANTS:
            break
    return plans
