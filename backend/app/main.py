"""ApplyPilot API."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.auth import router as auth_router
from app.routers.agents import router as agents_router
from app.routers.answers import router as answers_router
from app.routers.autofill import router as autofill_router
from app.routers.email import router as email_router
from app.routers.memory import router as memory_router
from app.routers.pageloop import router as pageloop_router
from app.routers.resume import router as resume_router
from app.routers.templates import router as templates_router
from app.routers.tokens import router as tokens_router

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)  # never log request URLs with tokens
config.auth_mode()  # fail fast on a bad AUTH_MODE

app = FastAPI(title="ApplyPilot API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.allowed_origins(),
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)


@app.middleware("http")
async def no_store(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/v1/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/healthz")
def health():
    return {"status": "ok"}


for router in (auth_router, resume_router, templates_router, email_router, answers_router, autofill_router, pageloop_router, agents_router, memory_router, tokens_router):
    app.include_router(router)
