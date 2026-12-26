import subprocess

import numpy as np
import pytest
import soundfile as sf

from downbeat.analysis import audio as audio_module
from downbeat.analysis.audio import (
    SR,
    AudioError,
    Tags,
    clean_isrc,
    clean_tag,
    decode,
    fix_cyrillic,
    read_tags,
)


def write_sine(path, seconds=5.0, sr=22050):
    t = np.arange(int(seconds * sr)) / sr
    sf.write(path, 0.5 * np.sin(2 * np.pi * 440 * t), sr)


def test_decodes_to_44k_stereo(tmp_path):
    path = tmp_path / "sine.wav"
    write_sine(path)
    audio = decode(path)
    assert audio.sr == SR
    assert audio.samples.shape[1] == 2
    assert audio.duration == pytest.approx(5.0, abs=0.01)


def test_rejects_text_file(tmp_path):
    path = tmp_path / "notes.mp3"
    path.write_text("not audio")
    with pytest.raises(AudioError, match="not an audio file"):
        decode(path)


def test_rejects_too_long(tmp_path, monkeypatch):
    path = tmp_path / "sine.wav"
    write_sine(path)
    monkeypatch.setattr(audio_module, "MAX_SECONDS", 3)
    with pytest.raises(AudioError, match="longer than"):
        decode(path)


def test_rejects_missing_file(tmp_path):
    with pytest.raises(AudioError, match="not found"):
        decode(tmp_path / "nothing.mp3")


def test_rejects_too_big(tmp_path, monkeypatch):
    path = tmp_path / "sine.wav"
    write_sine(path)
    monkeypatch.setattr(audio_module, "MAX_BYTES", 1000)
    with pytest.raises(AudioError, match="larger than"):
        decode(path)


def test_length_limit_does_not_trust_the_file_header(tmp_path, monkeypatch):
    path = tmp_path / "sine.flac"
    write_sine(path)
    data = bytearray(path.read_bytes())
    # FLAC keeps the total number of samples in the low 36 bits of bytes 18-25. Say 1 s.
    data[21] &= 0xF0
    data[22:26] = (22050).to_bytes(4, "big")
    path.write_bytes(data)
    assert sf.info(path).duration == pytest.approx(1.0)
    monkeypatch.setattr(audio_module, "MAX_SECONDS", 3)
    with pytest.raises(AudioError, match="longer than"):
        decode(path)


def test_length_limit_does_not_trust_the_timestamps(tmp_path, monkeypatch):
    write_sine(tmp_path / "sine.wav", seconds=60)
    path = tmp_path / "zero.mkv"
    # Every packet says that it starts at 0:00, so ffmpeg never reaches the -t limit.
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", tmp_path / "sine.wav", "-bsf:a", "setts=ts=0", path],
        check=True,
    )
    sizes = []
    run = subprocess.run

    def measured(*args, **kwargs):
        result = run(*args, **kwargs)
        sizes.append(len(result.stdout))
        return result

    monkeypatch.setattr(audio_module.subprocess, "run", measured)
    monkeypatch.setattr(audio_module, "MAX_SECONDS", 3)
    with pytest.raises(AudioError, match="longer than"):
        decode(path)
    assert sizes[0] < 5 * SR * 8  # not the whole minute


def test_ctrl_c_does_not_reach_ffmpeg(tmp_path, monkeypatch):
    """Or a worker that is stopped would mark the song as "not an audio file"."""
    alone = []
    run = subprocess.run

    def noted(*args, **kwargs):
        alone.append(kwargs.get("start_new_session"))
        return run(*args, **kwargs)

    monkeypatch.setattr(audio_module.subprocess, "run", noted)
    audio_module.write_mp3(np.zeros((SR, 2)), SR, tmp_path / "a.mp3")
    decode(tmp_path / "a.mp3")
    assert alone == [True, True]


def test_rejects_playlists_that_point_to_other_files(tmp_path):
    write_sine(tmp_path / "someone_else.wav")
    path = tmp_path / "upload.mp3"
    path.write_text("ffconcat version 1.0\nfile someone_else.wav\nduration 5\n")
    with pytest.raises(AudioError, match="not an audio file"):
        decode(path)


@pytest.mark.parametrize("name", ["-dash.wav", "AC:DC.wav", "Жарава ♭.wav"])
def test_any_file_name_works(tmp_path, monkeypatch, name):
    write_sine(tmp_path / name)
    monkeypatch.chdir(tmp_path)
    assert decode(name).duration == pytest.approx(5.0, abs=0.01)


def test_decoding_keeps_the_level(tmp_path):
    path = tmp_path / "stereo.wav"
    wave = 0.5 * np.sin(2 * np.pi * 440 * np.arange(SR) / SR)
    sf.write(path, np.stack([wave, wave], axis=1), SR)
    assert np.abs(decode(path).samples).max() == pytest.approx(0.5, abs=0.001)


@pytest.mark.parametrize("bad", [np.nan, np.inf, 3e38])
def test_rejects_samples_that_are_not_numbers(tmp_path, bad):
    path = tmp_path / "damaged.wav"
    samples = np.zeros(SR, dtype=np.float32)
    samples[100] = bad
    sf.write(path, samples, SR, subtype="FLOAT")
    with pytest.raises(AudioError, match="damaged"):
        decode(path)


def tagged(path, **tags):
    options = [part for name, value in tags.items() for part in ("-metadata", f"{name}={value}")]
    sine = ["-f", "lavfi", "-i", "sine=duration=0.2"]
    subprocess.run(["ffmpeg", "-v", "error", *sine, *options, path], check=True)
    return path


@pytest.mark.parametrize("ending, isrc", [("mp3", "TSRC"), ("flac", "ISRC"), ("ogg", "ISRC")])
def test_reads_the_tags(tmp_path, ending, isrc):
    path = tagged(
        tmp_path / f"a.{ending}", title="Искам те", artist="Графа", **{isrc: "us-rc1-76-07839"}
    )
    assert read_tags(path) == Tags("Искам те", "Графа", "USRC17607839")


def test_tags_that_cannot_be_used_are_left_out(tmp_path):
    path = tagged(tmp_path / "a.mp3", title=" \n ", artist="Unknown Artist", TSRC="not a number")
    assert read_tags(path) == Tags()
    path = tagged(tmp_path / "b.flac", title="x" * 5000, artist="Two\nlines")
    assert read_tags(path) == Tags("x" * 200, "Two lines")
    assert clean_tag("a\0b") == "a b"
    assert clean_tag("\ufffd\ufffd") is clean_tag("\u200b") is clean_tag(None) is None


def test_the_title_of_the_cover_is_not_the_title_of_the_song(tmp_path):
    song, path = tagged(tmp_path / "a.mp3", artist="A"), tmp_path / "b.mp3"
    picture = ["-f", "lavfi", "-i", "color=size=16x16:duration=0.1:rate=10"]
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", song, *picture, "-map", "0:a", "-map", "1:v",
         "-c:a", "copy", "-c:v", "png", "-frames:v", "1", "-disposition:v", "attached_pic",
         "-metadata:s:v", "title=Front cover", path], check=True,
    )  # fmt: skip
    probe = ["ffprobe", "-v", "error", "-show_entries", "stream_tags", path]
    assert b"Front cover" in subprocess.run(probe, capture_output=True, check=True).stdout
    assert read_tags(path) == Tags(None, "A")


@pytest.mark.parametrize(
    "text, fixed",
    [("Ãðàôà", "Графа"), ("Èñêàì òå", "Искам те"), ("Ãðàôà ft. B", "Графа ft. B"),
     ("Beyoncé", "Beyoncé"), ("Mötley Crüe", "Mötley Crüe"), ("Été", "Été"), ("÷", "÷"),
     ("Графа", "Графа"), ("ÃðàôàЖ", "ÃðàôàЖ"), ("Ãðàôà\x98", "Ãðàôà\x98"), ("", "")],
)  # fmt: skip
def test_old_cyrillic_tags(text, fixed):
    assert fix_cyrillic(text) == fixed


def test_old_cyrillic_tags_in_a_file(tmp_path):
    path = tagged(tmp_path / "a.mp3", title="Èñêàì òå", artist="Ãðàôà")
    assert read_tags(path) == Tags("Искам те", "Графа")


def test_broken_files_have_no_tags(tmp_path, monkeypatch):
    path = tmp_path / "notes.mp3"
    path.write_text("not audio")
    assert read_tags(path) == read_tags(tmp_path / "nothing.mp3") == Tags()
    write_sine(tmp_path / "someone_else.wav")
    path.write_text("ffconcat version 1.0\nfile someone_else.wav\nduration 5\n")
    assert read_tags(path) == Tags()

    def fails(error):
        def run(*args, **kwargs):
            raise error

        monkeypatch.setattr(audio_module.subprocess, "run", run)
        return read_tags(path)

    assert fails(subprocess.TimeoutExpired("ffprobe", 1)) == Tags()
    assert fails(FileNotFoundError()) == Tags()  # ffprobe is not installed


@pytest.mark.parametrize(
    "text, isrc",
    [("USRC17607839", "USRC17607839"), ("us-rc1-76-07839 ", "USRC17607839"), ("", None),
     (None, None), ("USRC1760783", None), ("1SRC17607839", None), ("USRC1760783٩", None)],
)  # fmt: skip
def test_isrc(text, isrc):
    assert clean_isrc(text) == isrc
