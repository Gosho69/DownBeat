import pytest

from downbeat.streaming import Song
from downbeat.streaming.match import File, find_matches, shares_artist, simplify, split_title


def song(title, *artists, length=200.0, isrc=None):
    return Song(title, list(artists), length, isrc, url=None)


def file(title, artist=None, length=200.0, isrc=None, id=1):
    return File(id, title, artist, isrc, length)


def match(wanted, *files):
    [found] = find_matches([wanted], list(files))
    return found


@pytest.mark.parametrize(
    "wanted, ours",
    [
        (song("One More Time", "Daft Punk"), file("One More Time", "Daft Punk")),
        (song("One More Time", "Daft Punk"), file("Daft Punk - One More Time")),
        (song("One More Time", "Daft Punk"), file("Daft Punk - One More Time", "Daft Punk")),
        (song("One More Time", "Daft Punk"), file("01 - Daft Punk - One More Time")),
        (song("One More Time", "Daft Punk"), file("03. One More Time", "Daft Punk")),
        (song("One More Time", "Daft Punk"), file("Daft_Punk_-_One_More_Time_(Original_Mix)")),
        (
            song("One More Time - Radio Edit", "Daft Punk"),
            file("One More Time [Radio Edit]", "daft punk"),
        ),
        (song("Strobe - Extended Mix", "deadmau5"), file("Strobe (Extended Version)", "Deadmau5")),
        (song("Levels - Original Mix", "Avicii"), file("Levels", "Avicii")),
        (song("Heroes - 2017 Remaster", "David Bowie"), file("Heroes", "David Bowie")),
        (song("Heroes", "David Bowie"), file("Heroes (Remastered 2011)", "David Bowie")),
        (song("Déjà Vu (feat. JAY-Z)", "Beyoncé", "JAY-Z"), file("Deja Vu", "Beyonce")),
        (song("Deja Vu", "Beyoncé"), file("Beyonce feat. Jay-Z - Deja Vu ft. Jay-Z")),
        (song("Sun & Moon", "Above & Beyond"), file("Sun and Moon", "Above and Beyond feat. X")),
        (song("Firestarter", "The Prodigy"), file("Prodigy - Firestarter (Official Video)")),
        (song("Lean On", "Major Lazer", "DJ Snake", "MØ"), file("Lean On", "MO, DJ Snake")),
        (song("Искам те", "Графа"), file("ГРАФА – ИСКАМ ТЕ")),
        (song("???", "Signs"), file("???", "Signs")),
        (song("÷", "Ed Sheeran"), file("Ed Sheeran - ÷")),
        (song("Don't Stop", "ATB"), file("Dont Stop", "ATB")),
        (
            song("(I Can't Get No) Satisfaction", "Stones"),
            file("I Can’t Get No Satisfaction", "Stones"),
        ),
        (song("99 Problems", "JAY-Z"), file("99 Problems", "Jay Z")),
        (song("Live Forever", "Oasis"), file("Oasis - Live Forever")),
        (song("Song - Radio Edit", "A"), file("Song feat. B Radio Edit", "A")),
        (song("Song (VIP Mix)", "A"), file("A - Song (feat. B & C VIP Mix)")),
        (song("Song", "A"), file("Song (feat. B) [Free Download]", "A")),
        (song("Song", "A"), file("Song feat. B Original Mix (HD)", "A")),
        (song("Song", "A"), file("Song (Audio) (Visualiser)", "A")),
        (song("Song (Official Music Video)", "A"), file("Song [Video HQ]", "A")),
        (song("Video Games", "Lana Del Rey"), file("01 - Lana Del Rey - Video Games")),
        (song("One", "U2", length=200), file("One", "U2", length=202)),
    ],
)
def test_the_same_song_written_in_another_way(wanted, ours):
    found = match(wanted, ours)
    assert (found.kind, found.track_id, found.reason) == ("strong", 1, None)


@pytest.mark.parametrize(
    "wanted, ours, reason",
    [
        (
            song("Strobe", "deadmau5"),
            file("Strobe (Extended Mix)", "deadmau5"),
            "Another version: Extended Mix",
        ),
        (
            song("Strobe - Radio Edit", "deadmau5"),
            file("Strobe", "deadmau5"),
            "The playlist has another version: Radio Edit",
        ),
        (
            song("Strobe (Dub)", "deadmau5"),
            file("Strobe [Live] (Club Mix)", "deadmau5"),
            "Another version: Live, Club Mix",
        ),
        (
            song("Levels", "Avicii"),
            file("Levels", "Avicii", length=242.3),
            "The length differs by 0:42",
        ),
        (
            song("Levels", "Avicii"),
            file("Levels", "Avicii", length=59.6),
            "The length differs by 2:20",
        ),
        (
            song("Levels", "Avicii"),
            file("Levels", "Avicii", length=None),
            "The length is not known",
        ),
        (
            song("Levels", "Avicii", length=None),
            file("Levels", "Avicii"),
            "The length is not known",
        ),
        (song("Levels", "Avicii"), file("Levels"), "The file names no artist"),
        (song("Levels", "Avicii"), file("07 Levels"), "The file names no artist"),
        (song("Levels"), file("Levels", "Avicii"), "The playlist names no artist"),
    ],
)
def test_a_song_to_check_says_what_is_different(wanted, ours, reason):
    found = match(wanted, ours)
    assert (found.kind, found.track_id, found.reason) == ("check", 1, reason)


@pytest.mark.parametrize(
    "title, version",
    [
        ("Song feat. B Instrumental", "Instrumental"),
        ("Song (feat. Y & Z Remix)", "Remix"),
        ("Song ft. B VIP Mix", "VIP Mix"),
        ("Song (Official Karaoke)", "Official Karaoke"),
        ("Song (Official Piano Cover)", "Official Piano Cover"),
        ("Song (With Orchestra)", "Orchestra"),
        ("Song (with Strings)", "Strings"),
        ("Song (Reprise)", "Reprise"),
        ("Song - Orchestral", "Orchestral"),
        ("Song [Clean]", "Clean"),
        ("Song (Mixed)", "Mixed"),
        ("Song (Video Edit)", "Video Edit"),
    ],
)
def test_another_version_is_never_taken_for_the_song(title, version):
    found = match(song("Song", "A"), file(title, "A"))
    assert (found.kind, found.reason) == ("check", f"Another version: {version}")


@pytest.mark.parametrize(
    "wanted, ours",
    [
        (song("Hello", "Adele"), file("Hello", "Lionel Richie")),
        (song("Hello", "Adele"), file("Lionel Richie - Hello")),
        (song("Wish (Part 1)", "The Cure"), file("Wish (Part 2)", "The Cure")),
        (song("???", "Signs"), file("!!!", "Signs")),
        (song("Кино", "Група"), file("Вино", "Група")),
        (song("", "Nobody"), file("Nobody - ")),
        (song("Hello", "Adele"), file("Hello Again", "Adele")),
    ],
)
def test_other_songs_do_not_match(wanted, ours):
    found = match(wanted, ours)
    assert (found.kind, found.track_id, found.reason) == ("none", None, None)


def test_the_number_of_the_recording_counts_most():
    same_name = file("Levels", "Avicii", id=1)
    same_number = file("Track 5", isrc="SEUM71100963", length=None, id=2)
    found = match(song("Levels", "Avicii", isrc="se-um7-11-00963"), same_name, same_number)
    assert (found.kind, found.track_id) == ("exact", 2)
    # A file without a number doesn't match a song without one.
    assert match(song("Levels", "Avicii"), file("Other", "Avicii")).kind == "none"


def test_an_edit_with_the_number_of_the_original_is_checked():
    number = "SEUM71100963"
    wanted = song("Levels", "Avicii", isrc=number)
    edit = file("Levels", "Avicii", length=242, isrc=number, id=1)
    unknown = file("Levels", "Avicii", length=None, isrc=number, id=2)
    near = file("Levels", "Avicii", length=210, isrc=number, id=3)
    no_number = file("Levels", "Avicii", id=4)

    def found(*files):
        best = match(wanted, *files)
        return best.kind, best.track_id, best.reason

    assert found(edit) == ("check", 1, "The length differs by 0:42")
    assert found(edit, unknown) == ("exact", 2, None)
    assert found(edit, unknown, near, no_number) == ("exact", 3, None)
    assert found(edit, no_number) == ("strong", 4, None)


def test_the_best_rule_wins_and_then_the_closest_length():
    files = [
        file("Levels", length=200, id=1),  # no artist
        file("Levels", "Avicii", length=202, id=2),
        file("Levels", "Avicii", length=201, id=3),
        file("Levels", "Avicii", length=201, id=4),
        file("Levels", "Avicii", length=None, id=5),
    ]
    assert match(song("Levels", "Avicii"), *files).track_id == 3
    assert match(song("Levels", "Avicii", length=300), *files).track_id == 2


def test_every_song_gets_an_answer_in_order():
    files = [file("One", "A", id=1), file("Two", "A", id=2)]
    found = find_matches([song("Two", "A"), song("Three", "A"), song("One", "A")], files)
    assert [m.track_id for m in found] == [2, None, 1]


def test_titles_are_split_into_name_and_version():
    title = split_title("Song (feat. B [of C]) [D Remix] - Remastered 2011")
    assert (title.name, title.version, title.version_text) == ("song", {"d", "remix"}, "D Remix")
    assert split_title("(Live)").name == "live"  # never without a name
    assert split_title("Ft. Worth Blues").name == "ft worth blues"


def test_artists_are_compared_by_whole_words():
    assert shares_artist(["Bob Marley & The Wailers"], "Bob Marley")
    assert shares_artist(["AC/DC"], "ac-dc")
    assert not shares_artist(["Sia"], "Siavash")
    assert not shares_artist([""], "Anyone")
    assert simplify("  Beyoncé – Déjà_Vu! ") == "beyonce deja vu"
