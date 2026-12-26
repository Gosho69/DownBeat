"""App settings, read from environment variables or the root .env file."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT_DIR / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://localhost:5432/postgres"  # set in .env (Supabase)
    redis_url: str = "redis://localhost:6379/0"
    data_dir: Path = ROOT_DIR / "data"
    models_dir: Path = ROOT_DIR / "models"
    use_mixscorer: bool = False  # let the trained model move the mixes, see scorer/pick.py
    jwt_secret: str = "change-me"
    cookie_secure: bool = True  # send login cookies over HTTPS only
    # Playlist import. Without its client ID a service can't be connected, see README.
    spotify_client_id: str = ""
    tidal_client_id: str = ""
    web_url: str = "http://localhost:3000"
    # Where the services send the browser after the login. Must be the same in their dashboards.
    oauth_redirect_url: str = "http://127.0.0.1:8000/connections/callback"


settings = Settings()
