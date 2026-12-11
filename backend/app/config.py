from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Tuple
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE_PATH = BACKEND_DIR / ".env"

_PLACEHOLDER_KEYS = {"", "your_gemini_api_key", "your_api_key_here", "replace_me"}


class Settings(BaseSettings):
    """Application settings loaded from environment variables or backend/.env."""

    gemini_api_key: str = ""
    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    frontend_origin: str = "http://localhost:5173"
    cors_origin_regex: str = ""
    database_url: str = "sqlite:///./briefready.db"
    rate_limit_per_minute: int = 30
    ai_timeout_seconds: int = 45
    max_request_length: int = 12000

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins(self) -> List[str]:
        origins = [o.strip().rstrip("/") for o in self.frontend_origin.split(",") if o.strip()]
        if not origins:
            origins = ["http://localhost:5173"]
        expanded: List[str] = []
        for origin in origins:
            if origin not in expanded:
                expanded.append(origin)
            if "://localhost" in origin:
                twin = origin.replace("://localhost", "://127.0.0.1", 1)
                if twin not in expanded:
                    expanded.append(twin)
            elif "://127.0.0.1" in origin:
                twin = origin.replace("://127.0.0.1", "://localhost", 1)
                if twin not in expanded:
                    expanded.append(twin)
        return expanded

    @property
    def effective_gemini_key(self) -> str:
        for candidate in (self.gemini_api_key, self.google_api_key):
            cleaned = (candidate or "").strip()
            if cleaned and cleaned.lower() not in _PLACEHOLDER_KEYS:
                return cleaned
        return ""

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.effective_gemini_key)


_cached_signature: Optional[Tuple[int, int]] = None
_cached_settings: Optional[Settings] = None


def _env_file_signature() -> Tuple[int, int]:
    if not ENV_FILE_PATH.exists():
        return (0, 0)
    stat = ENV_FILE_PATH.stat()
    return (stat.st_mtime_ns, stat.st_size)


def get_settings() -> Settings:
    """Return Settings, automatically reloading if backend/.env is created or modified."""
    global _cached_signature, _cached_settings
    sig = _env_file_signature()
    if _cached_settings is None or _cached_signature != sig:
        _cached_settings = Settings()
        _cached_signature = sig
    return _cached_settings


def invalidate_settings_cache() -> None:
    global _cached_signature, _cached_settings
    _cached_signature = None
    _cached_settings = None


def save_gemini_api_key(api_key: str, env_path: Path = ENV_FILE_PATH) -> Settings:
    """Persist a user-provided Gemini API key to backend/.env (write-only helper)."""
    cleaned = api_key.strip()
    if not cleaned or cleaned.lower() in _PLACEHOLDER_KEYS:
        raise ValueError("Please enter a valid Gemini API key.")
    if any(ch in cleaned for ch in ("\r", "\n")):
        raise ValueError("API key must be a single line.")
    if len(cleaned) < 20:
        raise ValueError("API key looks too short. Please paste your full Gemini API key.")

    if env_path.exists():
        content = env_path.read_text(encoding="utf-8")
    else:
        example_path = env_path.parent / ".env.example"
        content = (
            example_path.read_text(encoding="utf-8")
            if example_path.exists()
            else "GEMINI_MODEL=gemini-2.5-flash\nFRONTEND_ORIGIN=http://localhost:5173\nDATABASE_URL=sqlite:///./briefready.db\n"
        )

    if re.search(r"^GEMINI_API_KEY=.*$", content, flags=re.MULTILINE):
        updated = re.sub(
            r"^GEMINI_API_KEY=.*$",
            f"GEMINI_API_KEY={cleaned}",
            content,
            flags=re.MULTILINE,
        )
    else:
        prefix = "" if content.endswith("\n") or not content else "\n"
        updated = f"{content}{prefix}GEMINI_API_KEY={cleaned}\n"

    env_path.write_text(updated, encoding="utf-8")
    invalidate_settings_cache()
    return get_settings()
