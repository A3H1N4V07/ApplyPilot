"""Test helpers: a fresh local workspace (own SQLite file) per client, AI switched off."""

import os
import tempfile

from fastapi.testclient import TestClient

ORIGIN = "http://localhost:5173"
os.environ.update({"AUTH_MODE": "local", "ALLOWED_ORIGINS": ORIGIN})
for name in ("LLM_API_KEY", "LLM_MODEL", "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "DATABASE_URL", "SESSION_SECRET", "FERNET_KEY"):
    os.environ.pop(name, None)
# Set TEST_DATABASE_URL to run the suite against PostgreSQL instead of throwaway SQLite files.
if os.getenv("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]

from app.main import app  # noqa: E402

_folders = []


def fresh_workspace():
    folder = tempfile.TemporaryDirectory(prefix="applypilot-test-")
    _folders.append(folder)
    os.environ["DATA_DIR"] = folder.name
    if os.getenv("DATABASE_URL"):
        from app.db import Base, engine

        Base.metadata.drop_all(engine())
        Base.metadata.create_all(engine())
    return folder.name


def signed_in_client() -> TestClient:
    fresh_workspace()
    client = TestClient(app, headers={"Origin": ORIGIN})
    token = client.post("/v1/auth/local").json()["token"]
    client.headers["Authorization"] = "Bearer " + token
    return client


def client_for_new_user(sub: str) -> TestClient:
    """A second, separate account in the same database."""
    from sqlalchemy.orm import Session

    from app.auth import issue_token
    from app.db import User, engine

    with Session(engine(), expire_on_commit=False) as session:
        user = User(sub=sub, name="Other", email="other@example.com")
        session.add(user)
        session.commit()
    return TestClient(app, headers={"Origin": ORIGIN, "Authorization": "Bearer " + issue_token(user)})
