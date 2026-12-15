from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Campus Incident Management API"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://campus:unconfigured@localhost:15432/campus_incident_management"
    )
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    evidence_dir: Path = Path("private_evidence")
    session_cookie_name: str = "cim_session"
    session_cookie_secure: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
