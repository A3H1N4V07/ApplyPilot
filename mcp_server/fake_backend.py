"""The real ApplyPilot backend with the AI replaced by a small fake, for testing the MCP server end to end.

    python fake_backend.py PORT DATA_DIR
"""

import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
port, data_dir = int(sys.argv[1]), sys.argv[2]
os.environ.update(DATA_DIR=data_dir, ALLOWED_ORIGINS="http://localhost:5173", AUTH_MODE="local", LLM_API_KEY="fake", LLM_MODEL="fake", LLM_BASE_URL="https://fake.example/v1")

import uvicorn  # noqa: E402

from app import llm  # noqa: E402

QUOTE = "Built a Python FastAPI service with PostgreSQL and pytest."


async def fake(system, user, timeout=60.0, tier="main", cache=True):
    if "Extract details" in system:
        return {"company": "Acme", "role": "Backend Engineer"}
    if "career assistant" in system:
        questions = re.findall(r"^\d+\. (.*)$", user.split("<questions>")[1], re.M)
        return {"answers": [{"question": q, "answer": "I built a FastAPI service and I enjoy backend work.", "sources": [QUOTE if i == 0 else "Led a team at Google"], "confidence": "high"} for i, q in enumerate(questions)]}
    return {"route": "unknown"}


llm.chat_json = fake
from app.main import app  # noqa: E402

uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
