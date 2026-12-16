"""Upload once, reuse everywhere: the original file, its text and a structured profile."""

import base64

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import Resume, User, get_session, now
from app.profile_extract import build_profile
from app.resume_parser import MAX_FILE_BYTES, ResumeError, extract_resume

router = APIRouter(prefix="/v1/resume", tags=["resume"])
TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def summary(resume: Resume | None) -> dict:
    if resume is None:
        return {"has_resume": False}
    return {
        "has_resume": True,
        "filename": resume.filename,
        "uploaded_at": resume.uploaded_at.isoformat(),
        "text": resume.text,
        "profile": resume.profile,
    }


def require_resume(session: Session, user: User) -> Resume:
    resume = session.get(Resume, user.id)
    if resume is None:
        raise HTTPException(409, "Upload your résumé on the Profile page first.")
    return resume


@router.get("")
def get_resume(user: User = Depends(current_user), session: Session = Depends(get_session)):
    return summary(session.get(Resume, user.id))


@router.post("")
async def upload_resume(
    file: UploadFile = File(...),
    user: User = Depends(current_user),
    session: Session = Depends(get_session),
):
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "File must be smaller than 2 MB.")
    filename = (file.filename or "").strip().replace("\\", "/").rsplit("/", 1)[-1][:150]
    extension = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if extension not in TYPES:
        raise HTTPException(400, "Upload a PDF or DOCX file.")
    try:
        text, _truncated = extract_resume(filename, data)
    except ResumeError as exc:
        raise HTTPException(400, str(exc)) from exc
    profile = await build_profile(text)
    resume = session.get(Resume, user.id) or Resume(user_id=user.id)
    resume.filename = filename
    resume.content_type = TYPES[extension]
    resume.data = data
    resume.text = text
    resume.profile = profile
    resume.uploaded_at = now()
    session.add(resume)
    if not user.name and profile.get("name"):
        user.name = str(profile["name"])[:120]
    if not user.email and profile.get("email"):
        user.email = str(profile["email"])[:254]
    session.commit()
    return summary(resume)


@router.get("/file")
def download_resume(user: User = Depends(current_user), session: Session = Depends(get_session)):
    resume = require_resume(session, user)
    return Response(
        resume.data,
        media_type=resume.content_type,
        headers={"Content-Disposition": f'attachment; filename="{resume.filename}"', "Cache-Control": "no-store"},
    )


@router.get("/file-base64")
def resume_base64(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """For the browser extension, which attaches the file to upload fields."""
    resume = require_resume(session, user)
    return {"name": resume.filename, "type": resume.content_type, "base64": base64.b64encode(resume.data).decode()}


@router.delete("")
def delete_resume(user: User = Depends(current_user), session: Session = Depends(get_session)):
    resume = session.get(Resume, user.id)
    if resume:
        session.delete(resume)
        session.commit()
    return {"has_resume": False}
