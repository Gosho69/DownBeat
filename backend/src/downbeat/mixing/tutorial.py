"""Turns a mix plan into steps for the DDJ-FLX4, with the control names printed on it.

Track A is on deck 1 and track B on deck 2. Bars are counted from the moment B comes in, so
"bar 1" is the first bar of the mix. If B is faded in first, that happens before bar 1.
"""

from downbeat.analysis import Analysis
from downbeat.mixing.plan import BEATS_PER_BAR, START, MixPlan, Ramp
from downbeat.mixing.structure import section_at
from downbeat.mixing.techniques import HALF_FILTER

DECKS = {"A": "deck 1", "B": "deck 2"}
MOVES = {  # (control, value it moves to)
    ("volume", 0): "pull the channel fader of {deck} all the way down",
    ("volume", 1): "push the channel fader of {deck} all the way up",
    ("low", 0): "turn LOW on {deck} fully left",
    ("low", 1): "turn LOW on {deck} back to 12 o'clock",
    ("mid", 0): "turn MID on {deck} fully left",
    ("filter", 1): "turn CFX on {deck} fully right",
    ("filter", HALF_FILTER): "turn CFX on {deck} right to about 3 o'clock",
    ("echo", 1): "press ON/OFF in the BEAT FX section",
}
SMALLEST_RANGE = 0.06  # TEMPO can be set to reach only 6% up and down


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def count(n: float, thing: str) -> str:
    return f"{n:g} {thing}" if n == 1 else f"{n:g} {thing}s"


def when(ramp: Ramp, lead: bool = False) -> str:
    """The time of a move in words."""
    if ramp.end == 0 and ramp.start >= -1:
        return "On the first beat of the mix" if lead else "At the same moment"
    first, last = ramp.start / BEATS_PER_BAR, ramp.end / BEATS_PER_BAR
    if ramp.end <= 0 and ramp.start < 0:
        if ramp.start < ramp.end:
            return f"Slowly over the last {count(-first, 'bar')} before the mix"
        if first == int(first):
            return f"{count(-first, 'bar')} before the mix"
        return f"{count(-ramp.start, 'beat')} before the mix"
    if ramp.end - ramp.start <= 1:  # quick moves finish on the first beat of a bar
        return f"On the first beat of bar {last + 1:g}"
    if last - first == 1:
        return f"During bar {last:g}"
    return f"Slowly over bars {first + 1:g} to {last:g}"


def join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def place(track: Analysis, bar: int) -> str:
    section = section_at(track, bar)
    where = f"bar {bar + 1}, at {clock(track.bars[bar])}"
    return f"{where}, in the {section}" if section else where


def write_tutorial(a: Analysis, b: Analysis, plan: MixPlan) -> list[str]:
    steps = ["Load track A on deck 1 and track B on deck 2."]

    change = plan.b_rate - 1
    if abs(change) < 0.0005:
        steps.append(f"Leave TEMPO on deck 2 at 0, so B plays at {b.bpm:.1f} BPM.")
    else:
        steps.append(
            f"Turn on Master Tempo for deck 2, so its key stays the same. Move TEMPO to"
            f" {change:+.1%}, so B plays at {b.bpm * plan.b_rate:.1f} BPM."
        )
    if abs(change) > SMALLEST_RANGE:
        steps[-1] += (
            " If the slider doesn't go that far, hold SHIFT and press BEAT SYNC on deck 2"
            " to choose a wider range."
        )
    steps.append(f"Set the cue point of deck 2 to {place(b, plan.entry_bar - plan.lead_bars)}.")

    # Controls that don't start in their normal position have to be set before the mix.
    first = {(r.deck, r.control): r for r in reversed(plan.ramps)}  # earliest ramp wins
    setup = [
        MOVES[control, r.from_value].format(deck=DECKS[deck])
        for (deck, control), r in sorted(first.items(), reverse=True)
        if r.from_value != START[control]
    ]
    if setup:
        steps.append(f"Get ready: {join(setup)}.")
    if any(r.control == "echo" for r in plan.ramps):
        steps.append(
            "In the BEAT FX section choose Echo on channel 1, 1 beat, with LEVEL/DEPTH just"
            " past the middle. Leave it off for now."
        )
        if not plan.beats_match:
            steps.append(
                f"Set the tempo of BEAT FX to B's {b.bpm:.0f} BPM: hold SHIFT and tap the right"
                " BEAT button in time with B."
            )

    # B has to play before its first control moves. The lead can be a little shorter than those
    # moves, because B's bars are not all equally long.
    b_starts = min([-plan.lead_beats, *(r.start for r in plan.ramps if r.deck == "B")])

    # Moves at the same time become one step.
    groups: dict[str, list[str]] = {}
    for r in sorted(plan.ramps, key=lambda r: r.end if r.end - r.start <= 1 else r.start):
        if r.start >= b_starts:
            groups.setdefault("play", [])
        groups.setdefault(when(r, plan.lead_bars > 0), []).append(
            MOVES[r.control, r.to_value].format(deck=DECKS[r.deck])
        )
    for time, moves in groups.items():
        if time == "play" and plan.lead_bars:
            about = "" if plan.beats_match else "About "
            steps.append(
                f"{about}{count(round(plan.lead_beats), 'beat')} before deck 1 reaches"
                f" {place(a, plan.exit_bar)}, press PLAY/PAUSE on deck 2. Bar {plan.entry_bar + 1}"
                " of B then lands on that bar, which is bar 1 of the mix."
            )
        elif time == "play":
            steps.append(
                f"When deck 1 reaches {place(a, plan.exit_bar)}, press PLAY/PAUSE on deck 2"
                " exactly on the first beat. This is bar 1 of the mix."
            )
        else:
            steps.append(f"{time}, {join(moves)}.")

    steps.append("Stop deck 1 and put its knobs back to the middle.")
    if any(r.control == "echo" for r in plan.ramps):
        steps.append("When the echo has faded, press ON/OFF in the BEAT FX section again.")
    return steps
