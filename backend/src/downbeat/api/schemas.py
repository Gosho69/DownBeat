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


class CrateIn(BaseModel):
    # Spaces around the name are removed before the length is checked.
    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=VISIBLE),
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
    status: str
    error: str | None
    created_at: datetime


class MixOut(MixSummaryOut):
    """`plans` and `problems` are null until the status is ready."""

    problems: list[str] | None
    plans: list[PlanOut] | None
