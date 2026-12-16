"""Guard local-only profile and Gmail operations against cross-origin requests."""
import os
from fastapi import HTTPException, Request

def require_local(request: Request):
    if request.client is None or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, "Local connections only.")
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origins = {x.strip() for x in os.getenv("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if x.strip() and x.strip() != "*"}
        if request.headers.get("origin") not in origins or request.headers.get("x-applypilot-local") != "1":
            raise HTTPException(403, "Local frontend origin required.")
    if request.headers.get("host", "") not in {"localhost:8000", "127.0.0.1:8000", "testserver"}:
        raise HTTPException(403, "Invalid local host.")
