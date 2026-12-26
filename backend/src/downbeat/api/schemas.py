"""What the API accepts and returns."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

MAX_ID = 2**31 - 1  # the largest number an id column can hold
NO_NUL = r"^[^\x00]*$"  # Postgres can't store this character in a text
# The same, with at least one letter, number, punctuation mark or symbol that can be seen.
VISIBLE = r"^[^\x00]*[\p{L}\p{N}\p{P}\p{S}][^\x00]*$"

# Lower case, so Ana@mail.com and ana@mail.com are the same account.
Email = Annotated[EmailStr, AfterValidator(str.lower)]

# The genres whose usual tempo we know, see downbeat.analysis.beats.TEMPO_RANGES.
Genre = Literal["edm", "pop", "hiphop", "rnb", "latin"]

TrackStatus = Literal["queued", "analysing", "ready", "failed"]
MixStatus = Literal["queued", "mixing", "ready", "failed"]
SetStatus = Literal["draft", "queued", "rendering", "ready", "failed"]

# Spaces around the name are removed before the length is checked.
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=VISIBLE)
]


class RegisterIn(BaseModel):
    email: Email
    password: str = Field(min_length=8, max_length=128)


class LoginIn(BaseModel):
    email: Email
    password: str = Field(max_length=128)
    client: Literal["web", "mobile"] = "web"


class RefreshIn(BaseModel):
    refresh_token: str


class TokensOut(BaseModel):
    """The web app gets its tokens as cookies, so for it both are null."""

    access_token: str | None = None
    refresh_token: str | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: str


class TrackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_id: int | None  # null for library tracks
    title: str
    artist: str | None
    genre: str | None
    source: str
    license: str | None
    status: TrackStatus
    error: str | None
    duration_s: float | None
    bpm: float | None
    key_camelot: str | None
    key_conf: float | None
    lufs: float | None
    created_at: datetime


class SectionOut(BaseModel):
    label: str
    start_s: float
    end_s: float
    first_bar: int  # index into bars
    n_bars: int


class AnalysisOut(BaseModel):
    """What the apps draw. The rest of downbeat.analysis.Analysis is for the mixer."""

    duration_s: float
    genre_group: str | None
    bpm: float
    steady_tempo: bool
    downbeat_agreement: float  # below 0.7 the bar starts are a guess
    key: str
    camelot: str
    lufs: float | None
    bars: list[float]  # start of every bar, in seconds
    sections: list[SectionOut]
    preview_start_s: float  # where the 30-second preview begins in the song
    bar_levels: list[list[float]]  # per bar in dB: low, mid, high, vocals, drums


class SwipeIn(BaseModel):
    liked: bool


MAX_CRATE_TRACKS = 200


def all_different(ids: list[int]) -> list[int]:
    if len(set(ids)) < len(ids):
        raise ValueError("The same song is in the list twice")
    return ids


class CrateIn(BaseModel):
    name: Name


class NewCrateIn(CrateIn):
    """A crate that is made with its songs, in this order."""

    track_ids: Annotated[
        list[Annotated[int, Field(ge=1, le=MAX_ID)]],
        Field(min_length=1, max_length=MAX_CRATE_TRACKS),
        AfterValidator(all_different),
    ]


class CrateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime
    tracks: list[TrackOut]


class MatchOut(BaseModel):
    track: TrackOut
    fit: float  # 0 to 1, see downbeat.mixing.fit


class MixIn(BaseModel):
    a_id: int = Field(ge=1, le=MAX_ID)  # the song that is playing
    b_id: int = Field(ge=1, le=MAX_ID)  # the song that comes in


class ReasonOut(BaseModel):
    term: str
    score: float
    text: str


class RampOut(BaseModel):
    """One move of one control, see downbeat.mixing.plan."""

    deck: str
    control: str
    start: float
    end: float
    from_value: float
    to_value: float


class PlanOut(BaseModel):
    technique: str
    name: str
    difficulty: str
    score: float
    scored_by: str
    exit_bar: int
    entry_bar: int
    length_bars: int
    lead_bars: int
    b_rate: float
    beats_match: bool
    reasons: list[ReasonOut]
    tutorial: list[str]
    ramps: list[RampOut]


class MixSummaryOut(BaseModel):
    """A mix in a list, without its plans: they are about 10 KB per mix."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    a: TrackOut
    b: TrackOut
    status: MixStatus
    error: str | None
    created_at: datetime


class MixOut(MixSummaryOut):
    """`plans` and `problems` are null until the status is ready."""

    problems: list[str] | None
    plans: list[PlanOut] | None


MAX_SET_TRACKS = 10


class SetIn(BaseModel):
    name: Name


class SetTracksIn(BaseModel):
    """All songs of the set in their new order."""

    track_ids: Annotated[
        list[Annotated[int, Field(ge=1, le=MAX_ID)]],
        Field(max_length=MAX_SET_TRACKS),
        AfterValidator(all_different),
    ]


class ChoiceIn(BaseModel):
    number: int | None = Field(ge=1, le=5)  # 1 is the first plan of the mix, null = automatic


class SetSummaryOut(BaseModel):
    id: int
    name: str
    status: SetStatus  # of the full mix
    error: str | None
    duration_s: float | None
    created_at: datetime
    n_tracks: int


class SetTrackOut(BaseModel):
    track: TrackOut
    start_s: float | None  # when the song is first heard in the full mix


class OptionOut(BaseModel):
    """One of the five plans of a transition. GET /mixes/{id} has the rest of it."""

    number: int
    name: str
    technique: str
    difficulty: str
    score: float
    scored_by: str
    exit_bar: int
    entry_bar: int
    length_bars: int
    fits: bool  # can be picked together with the user's other picks


class TransitionOut(BaseModel):
    mix_id: int | None
    status: MixStatus | Literal["missing"]
    error: str | None
    problems: list[str]  # why the songs don't fit
    choice: int | None  # number of the option in effect, null until all transitions are ready
    picked: bool  # by the user, not automatic
    options: list[OptionOut]


class SetOut(SetSummaryOut):
    """transitions[i] leads from tracks[i] into tracks[i + 1]."""

    tracks: list[SetTrackOut]
    transitions: list[TransitionOut]
    problem: str | None  # why no combination of options works


Service = Literal["spotify", "tidal"]


class ConnectionOut(BaseModel):
    service: Service
    available: bool  # its client ID is in .env
    status: Literal["off", "on", "expired"]  # expired: the user has to log in there again
    account: str | None  # the user's name on the service


class LoginAddressOut(BaseModel):
    url: str  # the service's own login page


class FinishIn(BaseModel):
    """What the service added to the address when it sent the browser back."""

    state: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=1, max_length=5000)


class PlaylistOut(BaseModel):
    id: str
    name: str
    n_songs: int | None  # null when the service doesn't say
    url: str | None  # the playlist on the service


class PlaylistSongOut(BaseModel):
    """A song on the service, and the track of ours that is probably the same."""

    title: str
    artist: str  # several are joined with commas, empty when the service names none
    duration_s: float | None
    url: str | None  # the song on the service, null for files the user added there
    match: Literal["exact", "strong", "check", "none"]  # see downbeat.streaming.match
    reason: str | None  # only for "check": what is different
    track: TrackOut | None  # null for "none"


class PlaylistSongsOut(BaseModel):
    songs: list[PlaylistSongOut]
    cut_off: bool  # the playlist has more songs than we show
