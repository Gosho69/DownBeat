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


def test_echo_out_starts_before_the_mix(track):
    text = steps(track(100), track(128), "echo_out", 0)
    assert text[1] == "Leave TEMPO on deck 2 at 0, so B plays at 128.0 BPM."
    assert "choose Echo on channel 1, 1 beat" in text[3]
    assert text[4] == "1 bar before the mix, turn LOW on deck 1 fully left."
    assert text[5] == "1 beat before the mix, press ON/OFF in the BEAT FX section."
    assert text[6].startswith("When deck 1 reaches bar 81")
    assert text[7] == "At the same moment, pull the channel fader of deck 1 all the way down."
    assert text[-1].startswith("When the echo has faded")


def test_filter_drop(track):
    text = steps(track(), track(), "filter_drop", 0)
    assert text[3] == "Slowly over the last 4 bars before the mix, turn CFX on deck 1 fully right."


def test_every_technique_can_be_explained(track):
    for name, technique in TECHNIQUES.items():
        for length in technique.lengths:
            text = steps(track(), track(), name, length)
            assert sum("PLAY/PAUSE" in s for s in text) == 1
