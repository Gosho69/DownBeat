"""The simple numbers MixScorer gets next to the MuQ embeddings.

They only use what the app knows before it renders: the two analyses and the plan. That is why
a fault we put into a training clip on purpose (shifted beats, wrong speed, two basses, a wrong
entry) does not show up here. The app never plans such a fault, so the number would give the
answer away in training and always be zero in the app. The model has to hear those faults.

Two numbers clearly differ between a correct and a broken clip, and in the app too: vocal_overlap,
which differs between mixes of the same songs, and key_distance, which differs between pairs of
songs but not between mixes of one pair. So accuracy on key and vocal mistakes must also be
reported for a model without these numbers.
"""

from downbeat.analysis import Analysis
from downbeat.analysis.key import camelot_distance
from downbeat.mixing.candidates import vocal_clash_bars
from downbeat.mixing.plan import BEATS_PER_BAR, Candidate, MixPlan
from downbeat.mixing.tempo import match_tempo


def transition_features(a: Analysis, b: Analysis, plan: MixPlan) -> dict[str, float]:
    tempo = match_tempo(a, b)
    # Whole bars of A. The small number is for a lead of 7.9999 beats.
    lead = int(plan.lead_beats / BEATS_PER_BAR + 0.01)
    c = Candidate(plan.technique, plan.exit_bar, plan.entry_bar, plan.length_bars, lead)
    together = plan.length_bars + lead
    clash = vocal_clash_bars(a, b, c, tempo) if together else 0
    beats = plan.length_bars * BEATS_PER_BAR + plan.lead_beats
    numbers = {
        "tempo_gap": abs(tempo.change),  # speed change B needs, 0.02 = 2 %
        "half_double": float(plan.b_beats_per_beat != 1),
        "vocal_overlap": clash / together if together else 0.0,  # share of the bars together
        "length_beats": beats,
        "length_s": beats * 60 / a.bpm,
        "key_distance": camelot_distance(a.camelot, b.camelot),  # steps on the Camelot wheel
        # How far the tracked beats are from our grid, so how exact the bar starts can be.
        "downbeat_error": max(t.grid_error_ms / 1000 * t.bpm / 60 for t in (a, b)),  # beats
    }
    return {name: round(float(value), 4) for name, value in numbers.items()}
