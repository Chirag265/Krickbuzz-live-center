import os
from dotenv import load_dotenv

load_dotenv()


def _normalize_db_url(url: str) -> str:
    # Some hosts still give "postgres://", which SQLAlchemy 2.x rejects
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


def _env_int(name: str, default: int, min_value: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(min_value, int(raw))
    except ValueError:
        return default


def _env_float(name: str, default: float, min_value: float = 0.0) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(min_value, float(raw))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in ("true", "1", "yes", "on")


_VALID_COMMENTARY_MODES = ("off", "wickets", "all")


def _env_commentary_mode() -> str:
    raw = os.getenv("LLM_COMMENTARY_MODE", "off").strip().lower()
    return raw if raw in _VALID_COMMENTARY_MODES else "off"


class Settings:
    DATABASE_URL: str = _normalize_db_url(os.getenv("DATABASE_URL", "").strip())
    JWT_SECRET: str = os.getenv("JWT_SECRET", "").strip()
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = _env_int("JWT_EXPIRE_HOURS", 24, min_value=1)
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,[http://127.0.0.1:5173](http://127.0.0.1:5173)"
        ).split(",")
        if origin.strip()
    ]
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "").strip().lower()
    ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "")
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b").strip()

    # Quota protection for Groq Free Tier (10 RPM / 100 RPD shared across org)
    # "off"     -> 0 background commentary calls (reserves quota for Ask AI & moderation)
    # "wickets" -> LLM commentary only on wickets (respecting cooldown & daily cap)
    # "all"     -> LLM commentary on throttled deliveries (respecting cooldown & daily cap)
    LLM_COMMENTARY_MODE: str = _env_commentary_mode()
    LLM_COMMENTARY_COOLDOWN_SEC: float = _env_float(
        "LLM_COMMENTARY_COOLDOWN_SEC", 60.0, min_value=10.0
    )
    LLM_SUMMARY_ENABLED: bool = _env_bool("LLM_SUMMARY_ENABLED", True)
    LLM_BG_MAX_CALLS_PER_DAY: int = _env_int(
        "LLM_BG_MAX_CALLS_PER_DAY", 15, min_value=0
    )


settings = Settings()

if not settings.DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing in backend/.env")
if not settings.JWT_SECRET:
    raise RuntimeError("JWT_SECRET is missing in backend/.env")