"""Test helpers: a fresh local workspace (own SQLite file) per client, AI switched off."""

import os
import tempfile

from fastapi.testclient import TestClient

ORIGIN = "http://localhost:5173"
os.environ.update({"AUTH_MODE": "local", "ALLOWED_ORIGINS": ORIGIN})
for name in ("LLM_API_KEY", "LLM_MODEL", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "DATABASE_URL", "SESSION_SECRET", "FERNET_KEY"):
    os.environ.pop(name, None)

from app.main import app  # noqa: E402

_folders = []


def fresh_workspace():
    folder = tempfile.TemporaryDirectory(prefix="applypilot-test-")
    _folders.append(folder)
    os.environ["DATA_DIR"] = folder.name
    return folder.name


def signed_in_client() -> TestClient:
    fresh_workspace()
    client = TestClient(app, headers={"Origin": ORIGIN})
    token = client.post("/v1/auth/local").json()["token"]
    client.headers["Authorization"] = "Bearer " + token
    return client
