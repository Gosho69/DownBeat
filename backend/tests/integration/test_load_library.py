import load_library
import pytest
from sqlalchemy import select

from downbeat.analysis import Analysis, load, save
from downbeat.core.files import analysis_path, preview_path
from downbeat.db.models import Mix, Track, User

pytestmark = pytest.mark.integration


@pytest.fixture
def jamendo(tmp_path, data_dir, monkeypatch):
    """Three tracks in the manifest. Track 3 isn't analysed yet."""
    monkeypatch.setattr(load_library, "ROOT", tmp_path)
    monkeypatch.setattr(load_library, "OUT", tmp_path / "out")
    monkeypatch.setattr(load_library, "PREVIEWS", tmp_path / "previews")
    rows = []
    for i in ("1", "2", "3"):
        file = f"data/audio/library-test/{i}.mp3"
        rows.append({"jamendo_id": i, "name": f"Song {i}", "artist_name": "Fox &amp; Mew",
                     "genre_group": "pop", "licence_url": "by", "file": file})  # fmt: skip
        for path in (tmp_path / file, tmp_path / "previews" / f"{i}.mp3"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"sound")
    for i in ("1", "2"):
        write_analysis(tmp_path, i, bpm=100.0)
    monkeypatch.setattr(load_library, "read_csv", lambda path: rows)
    return tmp_path


def write_analysis(folder, track_id, bpm):
    analysis = Analysis(
        file=f"{track_id}.mp3", duration_s=200.0, genre_group="pop", bpm=bpm, offset_s=0.1,
        steady_tempo=True, grid_error_ms=5.0, octave_fix="none", downbeat_agreement=1.0,
        key="A minor", camelot="8A", key_confidence=0.9, lufs=-9.5, peak_db=0.0,
        beats=[0.1], downbeats=[0.1], bars=[0.1], phrases=[0.1],
    )  # fmt: skip
    save(analysis, folder / "out" / f"{track_id}.json")


def library(db):
    query = select(Track).where(Track.audio_path.startswith("audio/library-test/"))
    return db.scalars(query.order_by(Track.audio_path)).all()


def test_analysed_tracks_become_library_tracks(jamendo, db):
    assert load_library.load_library(db) == (2, 1)
    first, second = library(db)
    assert (first.title, first.artist, first.genre) == ("Song 1", "Fox & Mew", "pop")
    assert (first.owner_id, first.status, first.license) == (None, "ready", "by")
    assert load(analysis_path(first.id)).bpm == 100
    assert preview_path(second.id).read_bytes() == b"sound"


def test_a_second_run_refreshes_and_adds_nothing(jamendo, db):
    load_library.load_library(db)
    ids = [t.id for t in library(db)]
    write_analysis(jamendo, "1", bpm=120.0)
    assert load_library.load_library(db) == (0, 1)
    tracks = library(db)
    assert [t.id for t in tracks] == ids
    assert tracks[0].bpm == 120
    assert load(analysis_path(ids[0])).bpm == 120


def test_only_a_changed_analysis_makes_old_mixes_fail(jamendo, db, monkeypatch):
    load_library.load_library(db)
    ids = [t.id for t in library(db)]
    user = User(email="ana@tests.example.com", password_hash="")
    db.add(user)
    db.flush()
    mix = Mix(user_id=user.id, a_id=ids[1], b_id=ids[0], status="ready", plans=[], problems=[])
    db.add(mix)
    db.commit()
    load_library.load_library(db)
    assert mix.status == "ready"
    write_analysis(jamendo, "1", bpm=120.0)
    with monkeypatch.context() as patch:  # stopped halfway, then run again
        patch.setattr(load_library.shutil, "copyfile", None)
        with pytest.raises(TypeError):
            load_library.load_library(db)
    load_library.load_library(db)
    assert load(analysis_path(ids[0])).bpm == 120
    assert (mix.status, mix.error) == ("failed", "A song was analysed again")
    assert (mix.plans, mix.problems) == (None, None)
