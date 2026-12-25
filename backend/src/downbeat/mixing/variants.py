"""The five best transitions that are different enough from each other."""

from collections import Counter

from downbeat.analysis import Analysis
from downbeat.mixing.candidates import b_lead, find_candidates
from downbeat.mixing.plan import BEATS_PER_BAR, Candidate, MixPlan, Reason
from downbeat.mixing.rules import score_candidate
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tempo import Tempo, match_tempo
from downbeat.mixing.tutorial import write_tutorial

VARIANTS = 5
# With 5 variants these two limits mean at least 3 techniques and 2 mix points.
MAX_PER_TECHNIQUE = 2
MAX_PER_POINT = 3
MAX_PER_ENTRY = 3  # so one bad entry point in B can't spoil all five
MAX_SWITCHES = 3  # so two of the five are blends when the beats match
MIN_BARS = 24  # three phrases, enough for two exits in A


class MixError(ValueError):
    """These two tracks can't be mixed."""


def make_plan(
    a: Analysis,
    b: Analysis,
    c: Candidate,
    tempo: Tempo,
    score: float = 0.0,
    reasons: list[Reason] | None = None,
) -> MixPlan:
    """Everything the renderer needs for one candidate."""
    technique = TECHNIQUES[c.technique]
    lead = b_lead(c, tempo)
    lead_s = b.bars[c.entry_bar] - b.bars[c.entry_bar - lead]
    return MixPlan(
        a=a.file,
        b=b.file,
        technique=c.technique,
        exit_bar=c.exit_bar,
        entry_bar=c.entry_bar,
        length_bars=c.length_bars,
        b_rate=round(tempo.rate, 6),
        b_beats_per_beat=tempo.b_beats_per_beat,
        ramps=technique.ramps((c.length_bars or c.lead_bars) * BEATS_PER_BAR),
        score=score,
        scored_by="b0",
        reasons=reasons or [],
        difficulty=technique.difficulty,
        tutorial=[],
        lead_bars=lead,
        beats_match=tempo.matched,
        lead_beats=round(lead_s / tempo.rate * a.bpm / 60, 4),
    )


def build_variants(a: Analysis, b: Analysis) -> list[MixPlan]:
    for track in (a, b):
        if len(track.bars) < MIN_BARS:
            raise MixError(f"{track.file}: only {len(track.bars)} bars, need {MIN_BARS}")

    tempo = match_tempo(a, b)
    scored = [(c, *score_candidate(a, b, c, tempo)) for c in find_candidates(a, b, tempo)]
    scored.sort(key=lambda s: -s[1])

    plans = []
    techniques, points, entries, used = Counter(), Counter(), Counter(), set()
    switches = [s for s in scored if not s[0].length_bars]
    blends = [s for s in scored if s[0].length_bars]
    # First the best with a limit on switches, then fill up from what is left.
    queue = scored + switches if blends else scored
    n_switches = 0
    for turn, (c, score, reasons) in enumerate(queue):
        is_switch = not c.length_bars
        if turn < len(scored) and blends and is_switch and n_switches == MAX_SWITCHES:
            continue
        point = (c.exit_bar, c.entry_bar)
        if (
            techniques[c.technique] == MAX_PER_TECHNIQUE
            or points[point] == MAX_PER_POINT
            or entries[c.entry_bar] == MAX_PER_ENTRY
            or (c.technique, point) in used  # the same move, only longer or shorter
        ):
            continue
        techniques[c.technique] += 1
        points[point] += 1
        entries[c.entry_bar] += 1
        used.add((c.technique, point))
        n_switches += is_switch

        plan = make_plan(a, b, c, tempo, score, reasons)
        plan.tutorial = write_tutorial(a, b, plan)
        plans.append(plan)
        if len(plans) == VARIANTS:
            break
    return sorted(plans, key=lambda p: -p.score)
