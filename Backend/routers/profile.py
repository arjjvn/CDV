from pathlib import Path
from typing import Optional
import logging

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from Backend.database_dependency import get_db
from Backend.routers.common import (
    templates,
    UPLOADS_DIR,
    NO_CACHE_HEADERS,
    get_cookie_user,
    role_redirect,
    get_user_skills,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Profile"])


@router.get("/pages/profile.html")
def redirect_profile_page():
    return RedirectResponse(url="/profile", status_code=303, headers=NO_CACHE_HEADERS)


@router.get("/profile", response_class=HTMLResponse)
async def user_profile_page(
    request: Request,
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context={
            "user": user,
            "skills": get_user_skills(user)
        },
        headers=NO_CACHE_HEADERS
    )


@router.post("/profile/upload-photo")
async def upload_photo(
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    filename = file.filename or "avatar.jpg"
    ext = Path(filename).suffix.lower()

    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        ext = ".jpg"

    avatar_filename = f"user_{user.id}{ext}"
    target_path = UPLOADS_DIR / avatar_filename
    content = await file.read()

    if content:
        target_path.write_bytes(content)
        user.profile_image = f"/assets/uploads/avatars/{avatar_filename}"

        try:
            db.commit()
        except Exception:
            db.rollback()

    referer = request.headers.get("referer")

    if referer and ("dashboard" in referer or "profile" in referer):
        return RedirectResponse(referer, status_code=303)

    return await role_redirect(user)


@router.post("/profile/skills/update")
async def update_profile_skills(
    request: Request,
    skill1: Optional[str] = Form(None),
    skill2: Optional[str] = Form(None),
    skill3: Optional[str] = Form(None),
    years_experience: Optional[int] = Form(None),
    previous_experience: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    user.skill1 = skill1.strip() if skill1 and skill1.strip() else None
    user.skill2 = skill2.strip() if skill2 and skill2.strip() else None
    user.skill3 = skill3.strip() if skill3 and skill3.strip() else None

    if years_experience is not None:
        user.years_experience = max(0, min(60, years_experience))

    if previous_experience is not None:
        user.previous_experience = previous_experience.strip()

    try:
        db.commit()
        db.refresh(user)
    except Exception as exc:
        db.rollback()
        logger.error("Failed to commit profile skills update: %s", exc)

    content_type = request.headers.get("content-type", "")
    accept = request.headers.get("accept", "")

    if "application/json" in content_type or "application/json" in accept:
        return {
            "success": True,
            "message": "Skills updated successfully.",
            "skills": [
                skill for skill in (user.skill1, user.skill2, user.skill3)
                if skill
            ],
            "years_experience": user.years_experience,
            "previous_experience": user.previous_experience
        }

    referer = request.headers.get("referer")

    if referer and ("dashboard" in referer or "profile" in referer):
        return RedirectResponse(referer, status_code=303)

    return RedirectResponse(
        "/profile",
        status_code=303
    )
