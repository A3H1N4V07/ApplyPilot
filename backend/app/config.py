"""Settings read from environment variables.

Values are read on each call so tests and the dev launcher can change them.
Local development needs no variables at all; hosting sets AUTH_MODE=google.
"""

import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

BACKEND_DIR = Path(__file__).resolve().parents[1]


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def auth_mode() -> str:
    """'google' (sign in with Google) or 'local' (single user on this computer).

    AUTH_MODE=auto (the default) uses Google sign-in whenever GOOGLE_CLIENT_ID is set.
    """
    mode = env("AUTH_MODE", "auto").lower()
    if mode == "auto":
        return "google" if google_client_id() else "local"
    if mode not in {"local", "google"}:
        raise RuntimeError("AUTH_MODE must be 'auto', 'local' or 'google'.")
    return mode


def data_dir() -> Path:
    path = Path(env("DATA_DIR") or BACKEND_DIR / ".data")
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_url() -> str:
    url = env("DATABASE_URL")
    if not url:
        return f"sqlite:///{data_dir() / 'applypilot.db'}"
    # Neon and Render hand out postgres:// URLs; SQLAlchemy needs the driver name.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def allowed_origins() -> list[str]:
    raw = env("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
    if "*" in origins:
        raise RuntimeError("ALLOWED_ORIGINS must list exact origins, not '*'.")
    return origins


def frontend_url() -> str:
    return env("FRONTEND_URL", allowed_origins()[0] if allowed_origins() else "http://localhost:5173").rstrip("/")


def secrets_required() -> bool:
    """Hosted deployments (Render sets RENDER) must configure secrets: their disk is wiped on restart."""
    return env("REQUIRE_SECRETS").lower() == "true" or bool(env("RENDER"))


def _local_secret(name: str, generate) -> str:
    """On your own computer a secret is generated once and kept in DATA_DIR."""
    if secrets_required():
        raise RuntimeError(f"Set the {name} environment variable.")
    path = data_dir() / name.lower()
    if not path.exists():
        path.write_text(generate(), encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:
            pass
    return path.read_text(encoding="utf-8").strip()


def session_secret() -> bytes:
    value = env("SESSION_SECRET") or _local_secret("SESSION_SECRET", lambda: secrets.token_urlsafe(48))
    if len(value) < 32:
        raise RuntimeError("SESSION_SECRET must be at least 32 characters.")
    return value.encode()


def fernet() -> Fernet:
    value = env("FERNET_KEY") or _local_secret("FERNET_KEY", lambda: Fernet.generate_key().decode())
    return Fernet(value.encode())


def google_client_id() -> str:
    return env("GOOGLE_CLIENT_ID")


def google_client_secret() -> str:
    return env("GOOGLE_CLIENT_SECRET")


def google_redirect_uri() -> str:
    return env("GOOGLE_REDIRECT_URI", "http://localhost:8000/v1/email/gmail/callback")


def gmail_configured() -> bool:
    return bool(google_client_id() and google_client_secret())


def llm_settings() -> tuple[str, str, str]:
    base = env("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai")
    return base.rstrip("/"), env("LLM_API_KEY"), env("LLM_MODEL")


def _number(name: str, default: float) -> float:
    try:
        return float(env(name, str(default)))
    except ValueError:
        return default


def llm_fast_model() -> str:
    """Optional cheaper model for simple steps (extraction, classification); falls back to LLM_MODEL."""
    return env("LLM_FAST_MODEL") or env("LLM_MODEL")


def llm_rpm() -> int:
    """Calls per minute the provider allows (0 turns client-side spacing off). Free Gemini tiers are around 10."""
    return int(_number("LLM_RPM", 10))


def llm_max_wait() -> float:
    """Longest a request may queue for a free rate-limit slot before it fails with a clear message."""
    return _number("LLM_MAX_WAIT", 30.0)


def llm_cache_seconds() -> int:
    return int(_number("LLM_CACHE_SECONDS", 1800))


def embed_model() -> str:
    """Embedding model for answer memory. Empty means keyword search only."""
    return env("EMBED_MODEL")


def embed_configured() -> bool:
    base, key, _ = llm_settings()
    return bool(base.startswith("https://") and key and embed_model())


def memory_min_similarity() -> float:
    """Cosine similarity a stored answer needs before it is offered. Depends on the embedding model."""
    return _number("MEMORY_MIN_SIMILARITY", 0.7)


def llm_configured() -> bool:
    base, key, model = llm_settings()
    return bool(base.startswith("https://") and key and model)


def daily_send_cap() -> int:
    try:
        cap = int(env("SEND_DAILY_CAP", "20"))
    except ValueError:
        cap = 20
    return max(1, min(cap, 200))
