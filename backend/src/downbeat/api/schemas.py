"""What the API accepts and returns."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

# Lower case, so Ana@mail.com and ana@mail.com are the same account.
Email = Annotated[EmailStr, AfterValidator(str.lower)]

# The genres whose usual tempo we know, see downbeat.analysis.beats.TEMPO_RANGES.
Genre = Literal["edm", "pop", "hiphop", "rnb", "latin"]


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
    status: str
    error: str | None
    duration_s: float | None
    bpm: float | None
    key_camelot: str | None
    key_conf: float | None
    lufs: float | None
    created_at: datetime
