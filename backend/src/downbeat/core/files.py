"""Where the files of tracks, mixes and sets are stored under data/."""

from pathlib import Path

from downbeat.core.settings import settings

UPLOADS = "uploads"  # inside data/


def data_path(relative: str) -> Path:
    return settings.data_dir / relative


def analysis_path(track_id: int) -> Path:
    return settings.data_dir / "analysis" / "tracks" / f"{track_id}.json"


def mix_folder(mix_id: int) -> Path:
    return settings.data_dir / "mixes" / "app" / str(mix_id)


def preview_path(track_id: int) -> Path:
    return settings.data_dir / "previews" / "tracks" / f"{track_id}.mp3"


def set_path(set_id: int) -> Path:
    return settings.data_dir / "sets" / f"{set_id}.mp3"
