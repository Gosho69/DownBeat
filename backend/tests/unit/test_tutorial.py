import pytest

from downbeat.mixing import build_variants
from downbeat.mixing.plan import MixPlan
from downbeat.mixing.techniques import TECHNIQUES
from downbeat.mixing.tutorial import write_tutorial


def steps(a, b, technique, length, rate=1.0, exit_bar=80, entry_bar=0):
    ramps = TECHNIQUES[technique].ramps(length * 4)
    plan = MixPlan(a.file, b.file, technique, exit_bar, entry_bar, length, rate, 1, ramps,
                   1.0, "b0", [], "", [])  # fmt: skip
    return write_tutorial(a, b, plan)


def test_bass_swap(track):
    assert steps(track(128), track(126), "bass_swap", 16, rate=128 / 126) == [
        "Load track A on deck 1 and track B on deck 2.",
        "Turn on Master Tempo for deck 2, so its key stays the same. Move TEMPO to +1.6%, so B"
        " plays at 128.0 BPM.",
        "Set the cue point of deck 2 to bar 1, at 0:00, in the intro.",
        "Get ready: pull the channel fader of deck 2 all the way down and turn LOW on deck 2"
        " fully left.",
        "When deck 1 reaches bar 81, at 2:30, in the outro, press PLAY/PAUSE on deck 2 exactly"
        " on the first beat. This is bar 1 of the mix.",
        "Slowly over bars 1 to 8, push the channel fader of deck 2 all the way up.",
        "On the first beat of bar 9, turn LOW on deck 1 fully left and turn LOW on deck 2 back"
        " to 12 o'clock.",
        "Slowly over bars 9 to 16, pull the channel fader of deck 1 all the way down.",
        "Stop deck 1 and put its knobs back to the middle.",
    ]


def test_a_large_tempo_change_may_need_a_wider_range(track):
    wider = "hold SHIFT and press BEAT SYNC on deck 2 to choose a wider range."
    assert steps(track(128), track(120), "bass_swap", 16, rate=128 / 120)[1].endswith(wider)
    assert steps(track(120), track(128), "bass_swap", 16, rate=120 / 128)[1].endswith(wider)
    assert "wider" not in steps(track(128), track(122), "bass_swap", 16, rate=128 / 122)[1]


def test_echo_out_starts_before_the_mix(track):
    text = steps(track(100), track(128), "echo_out", 0)
    assert text[1] == "Leave TEMPO on deck 2 at 0, so B plays at 128.0 BPM."
    assert "choose Echo on channel 1, 1 beat" in text[3]
    moves = "turn LOW on deck 1 fully left and press ON/OFF in the BEAT FX section."
    assert text[4] == f"1 beat before the mix, {moves}"
    assert text[5].startswith("When deck 1 reaches bar 81")
    assert text[6] == "At the same moment, pull the channel fader of deck 1 all the way down."
    assert text[-1].startswith("When the echo has faded")


def test_filter_drop(track):
    text = steps(track(), track(), "filter_drop", 0)
    move = "turn CFX on deck 1 right to about 3 o'clock."
    assert text[3] == f"Slowly over the last 4 bars before the mix, {move}"


def test_b_is_faded_in_before_the_switch(track):
    quiet = [[-40.0, -40.0, -40.0, -90.0, -40.0]] * 8  # so B doesn't start from bar 1
    levels = quiet + [[-20.0, -20.0, -20.0, -90.0, -20.0]] * 88
    a, b = track(100), track(125, bar_levels=levels)
    plan = next(p for p in build_variants(a, b) if p.technique == "echo_out" and p.lead_bars)
    text = "\n".join(plan.tutorial)
    assert f"bar {plan.entry_bar - plan.lead_bars + 1}, at" in plan.tutorial[2]
    assert "Get ready: pull the channel fader of deck 2 all the way down" in text
    assert "B's 125 BPM" in text
    assert f"About {round(plan.lead_beats)} beats before deck 1 reaches bar" in text
    order = ["press PLAY/PAUSE on deck 2", "push the channel fader of deck 2", "On the first beat"]
    assert [text.index(s) for s in order] == sorted(text.index(s) for s in order)


def test_every_technique_can_be_explained(track):
    for name, technique in TECHNIQUES.items():
        for length in technique.lengths:
            text = steps(track(), track(), name, length)
            assert sum("PLAY/PAUSE" in s for s in text) == 1


@pytest.mark.parametrize("technique", ["echo_out", "filter_drop"])
@pytest.mark.parametrize("lead_beats", [15.998, 16.0, 16.67])
def test_b_plays_before_its_fader_goes_up(track, technique, lead_beats):
    """Bars are rounded and can differ in length, so the lead is rarely exactly 16 beats."""
    ramps = TECHNIQUES[technique].ramps(16)
    plan = MixPlan("a", "b", technique, 80, 16, 0, 1.0, 1, ramps, 1.0, "b0", [], "", [],
                   lead_bars=4, lead_beats=lead_beats, beats_match=False)  # fmt: skip
    text = "\n".join(write_tutorial(track(), track(), plan))
    play = text.index("beats before deck 1 reaches bar 81")
    assert play < text.index("push the channel fader of deck 2")
