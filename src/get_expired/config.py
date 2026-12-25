from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


@dataclass(frozen=True, slots=True)
class Settings:
    catchdoms_api_key: str | None
    whoisfreaks_api_key: str | None
    whoisxml_api_key: str | None
    timeout: float
    user_agent: str
    env_path: Path | None

    @property
    def has_catchdoms(self) -> bool:
        return bool(self.catchdoms_api_key)

    @property
    def has_whoisfreaks(self) -> bool:
        return bool(self.whoisfreaks_api_key)

    @property
    def has_whoisxml(self) -> bool:
        return bool(self.whoisxml_api_key)


def _empty(val: str | None) -> str | None:
    if val is None:
        return None
    v = val.strip()
    return v or None


def load_settings(env_file: str | Path | None = None) -> Settings:
    """Load .env from app dir (and optional override path). Never prints secrets."""
    app_root = Path(__file__).resolve().parents[2]
    default_env = app_root / ".env"
    if env_file:
        load_dotenv(env_file, override=True)
        env_path = Path(env_file)
    elif default_env.is_file():
        load_dotenv(default_env, override=False)
        env_path = default_env
    else:
        load_dotenv(override=False)
        env_path = default_env if default_env.exists() else None

    timeout = float(os.getenv("GET_EXPIRED_TIMEOUT", "60"))
    ua = os.getenv(
        "GET_EXPIRED_USER_AGENT",
        "get-expired/0.1 (+local; PortWarden)",
    )
    return Settings(
        catchdoms_api_key=_empty(os.getenv("CATCHDOMS_API_KEY")),
        whoisfreaks_api_key=_empty(os.getenv("WHOISFREAKS_API_KEY")),
        whoisxml_api_key=_empty(os.getenv("WHOISXML_API_KEY")),
        timeout=timeout,
        user_agent=ua,
        env_path=env_path,
    )
