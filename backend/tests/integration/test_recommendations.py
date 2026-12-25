"""Made-up songs in four directions. Techno and house are close to each other."""

import embed_library
import numpy as np
import pytest
from sqlalchemy import select, update

from downbeat.analysis.audio import write_mp3
from downbeat.analysis.preview import PREVIEW_S
from downbeat.core.files import preview_path
from downbeat.db.models import Track, TrackEmbedding, User
from downbeat.features.muq import LAYERS
from downbeat.recs.taste import taste_of

pytestmark = pytest.mark.integration

SR = 44100
STYLES = {"techno": (1, 0, 0), "house": (0.8, 0.6, 0), "ballad": (-1, 0, 0), "salsa": (0, 0, 1)}


@pytest.fixture
def add_song(sessions):
    """Puts a song into the library. Without a style it has no embedding."""

    def add(style=None, status="ready"):
        with sessions() as session:
            track = Track(title=style or "?", source="jamendo", audio_path="a.mp3", status=status)
            session.add(track)
            session.flush()
            if style:
                embedding = np.zeros(1024)
                embedding[:3] = STYLES[style]
                session.add(TrackEmbedding(track_id=track.id, embedding=embedding))
            session.commit()
            return track.id

    return add


@pytest.fixture(autouse=True)
def only_these_songs(sessions):
    """Hides the library of the development database. The rollback brings it back."""
    with sessions() as session:
        session.execute(update(Track).values(status="queued"))
        session.commit()


def swipe(client, track_id, liked):
    assert client.put(f"/swipes/{track_id}", json={"liked": liked}).status_code == 204


def deck(client, limit=50):
    answer = client.get(f"/discover?limit={limit}")
    assert answer.status_code == 200
    return [track["title"] for track in answer.json()]


def places(titles, style):
    return [i for i, title in enumerate(titles) if title == style]


def test_songs_like_the_liked_ones_come_first(api, add_song):
    client = api("ana")
    swipe(client, add_song("techno"), liked=True)
    for style in ("ballad", "house", "salsa", "techno"):
        add_song(style)
    # Four songs is less than one random place, so the order is only by taste.
    assert deck(client, limit=4) == ["techno", "house", "salsa", "ballad"]


def test_skipped_songs_push_their_style_back(api, add_song):
    client = api("ana")
    swipe(client, add_song("techno"), liked=True)
    swipe(client, add_song("salsa"), liked=True)
    for style in ("techno", "salsa"):
        add_song(style)
    swipe(client, add_song("salsa"), liked=False)
    assert deck(client, limit=2) == ["techno", "salsa"]
    # After two techno skips, techno is the style that is skipped more.
    for _ in range(2):
        swipe(client, add_song("techno"), liked=False)
    assert deck(client, limit=2) == ["salsa", "techno"]


def test_a_skip_counts_half(api, add_song, db):
    client = api("ana")
    swipe(client, add_song("techno"), liked=True)
    swipe(client, add_song("salsa"), liked=False)
    user = db.scalar(select(User).where(User.email == "ana@tests.example.com"))
    assert taste_of(db, user)[:3].tolist() == [1, 0, -0.5]


def test_every_fifth_song_is_random(api, add_song):
    client = api("ana")
    swipe(client, add_song("techno"), liked=True)
    for _ in range(20):
        add_song("techno")
    for _ in range(20):
        add_song()  # no embedding, so only the random places can have them
    seen = set()
    for _ in range(10):
        other = places(deck(client, limit=20), "?")
        assert set(other) <= {4, 9, 14, 19}
        seen |= set(other)
    assert seen == {4, 9, 14, 19}


def test_the_deck_is_full_and_has_no_song_twice(api, add_song):
    client = api("ana")
    liked = add_song("techno")
    swipe(client, liked, liked=True)
    songs = {add_song(style) for style in ("techno", "house", None, None, None, None, "salsa")}
    answer = [track["id"] for track in client.get("/discover").json()]
    assert len(answer) == 7
    assert set(answer) == songs
    assert len(client.get("/discover?limit=6").json()) == 6
    assert len(client.get("/discover?limit=1").json()) == 1


def test_without_likes_the_order_is_random(api, add_song):
    client = api("ana")
    swipe(client, add_song("techno"), liked=False)
    swipe(client, add_song(), liked=True)  # a like without an embedding says nothing
    for _ in range(5):
        add_song("techno")
        add_song("ballad")
    assert len({tuple(deck(client)) for _ in range(6)}) > 1


def test_nobody_gets_the_taste_of_someone_else(api, add_song):
    ana, bob = api("ana"), api("bob")
    techno, ballad = add_song("techno"), add_song("ballad")
    swipe(ana, techno, liked=True)
    swipe(bob, ballad, liked=True)
    for style in ("ballad", "techno"):
        add_song(style)
    # The song that only the other one swiped is new here, and fits or doesn't.
    assert deck(ana, limit=3) == ["techno", "ballad", "ballad"]
    assert deck(bob, limit=3) == ["ballad", "techno", "techno"]


def test_songs_that_are_not_ready_are_never_recommended(api, add_song):
    client = api("ana")
    swipe(client, add_song("techno"), liked=True)
    add_song("techno", status="failed")
    assert deck(client) == []


def test_storing_replaces_the_old_embeddings(add_song, db):
    old, first, second = add_song("salsa"), add_song(), add_song("techno")
    embed_library.store(db, {first: np.full(1024, 3.0), second: np.arange(1024.0)})
    stored = db.scalars(select(TrackEmbedding).where(TrackEmbedding.track_id >= old)).all()
    assert {row.track_id for row in stored} == {first, second}
    a, b = (row.embedding for row in stored)
    assert np.dot(a, b) == pytest.approx(-1, abs=1e-5)  # two songs differ in opposite ways


def test_deleting_a_track_deletes_its_embedding(add_song, db):
    track_id = add_song("techno")
    db.delete(db.get(Track, track_id))
    db.commit()
    assert db.get(TrackEmbedding, track_id) is None


def test_the_script_listens_to_every_library_song(add_song, db, data_dir, monkeypatch, capsys):
    low, high, broken, _no_preview, upload = (add_song() for _ in range(5))
    queued = add_song(status="queued")
    owner = User(email="ana@tests.example.com", password_hash="x")
    db.add(owner)
    db.flush()
    db.get(Track, upload).owner_id = owner.id
    db.commit()
    for track_id, hertz in ((low, 200), (high, 2000), (broken, 0), (upload, 500), (queued, 500)):
        path = preview_path(track_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        if hertz:
            tone = np.sin(np.arange(PREVIEW_S * SR) * 2 * np.pi * hertz / SR)
            write_mp3(np.stack([tone, tone], axis=1), SR, path)
        else:
            path.write_bytes(b"not an mp3")

    def fake_embed(clips, device):
        """Like MuQ, but it only hears how often the sound crosses zero."""
        result = np.ones((1, len(LAYERS), 6, 1024))
        result[:, LAYERS.index(9), :, 0] += (np.diff(np.sign(clips[0])) != 0).mean()
        return result

    monkeypatch.setattr(embed_library, "embed", fake_embed)
    monkeypatch.setattr(embed_library, "default_device", lambda: "cpu")
    monkeypatch.setattr(embed_library, "SessionLocal", lambda: db)
    monkeypatch.setattr("sys.argv", ["embed_library.py"])
    embed_library.main()
    stored = {row.track_id: row.embedding for row in db.scalars(select(TrackEmbedding))}
    assert set(stored) == {low, high}
    assert stored[high][0] == pytest.approx(1, abs=1e-5)
    assert stored[low][0] == pytest.approx(-1, abs=1e-5)
    assert "left out" in capsys.readouterr().out
