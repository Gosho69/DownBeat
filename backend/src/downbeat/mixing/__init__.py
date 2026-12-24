"""Rule-based mixer: five ways to mix from track A into track B.

    plans = build_variants(analysis_a, analysis_b)

The steps, one module each:
    tempo.py       can the beats of A and B be matched, and at what speed does B play?
    structure.py   where do phrases and sections start?
    fit.py         do the songs belong together in energy and mood?
    candidates.py  every possible mix point with every technique that fits
    rules.py       B0, the hand-weighted score with a reason for every part
    techniques.py  what the faders and knobs do in each technique
    variants.py    the five best candidates that are different enough
    tutorial.py    the same moves as steps for the DDJ-FLX4
"""

from downbeat.mixing.plan import MixPlan
from downbeat.mixing.variants import MixError, build_variants

__all__ = ["MixError", "MixPlan", "build_variants"]
