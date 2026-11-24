from typing import Optional
import logging

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from Backend.database_dependency import get_db
from Backend.models import Assignment
from Backend.routers.common import (
    templates,
    NO_CACHE_HEADERS,
    get_cookie_user,
    role_redirect,
    get_user_skills,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Volunteer"])


@router.get("/pages/volunteer-dashboard.html")
def redirect_volunteer_page():
    return RedirectResponse(url="/volunteer/dashboard", status_code=303, headers=NO_CACHE_HEADERS)


@router.get("/volunteers/dashboard", response_class=HTMLResponse)
@router.get("/volunteer/dashboard", response_class=HTMLResponse)
async def volunteer_dashboard(
    request: Request,
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role != "volunteer":
        return await role_redirect(user)

    assignments = (
        db.query(Assignment)
        .filter(Assignment.volunteer_user_id == user.id)
        .order_by(Assignment.id.desc())
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="volunteer-dashboard.html",
        context={
            "user": user,
            "skills": get_user_skills(user),
            "assignments": assignments,
        },
        headers=NO_CACHE_HEADERS
    )


@router.post("/volunteer/assignments/{assignment_id}/respond")
@router.post("/volunteers/assignments/{assignment_id}/respond")
async def respond_to_assignment(
    assignment_id: int,
    request: Request,
    action: str = Form(...),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role != "volunteer":
        return await role_redirect(user)

    assignment = db.query(Assignment).filter(
        Assignment.id == assignment_id,
        Assignment.volunteer_user_id == user.id
    ).first()

    if not assignment:
        raise HTTPException(
            status_code=404,
            detail="Deployment assignment not found or not addressed to your account."
        )

    clean_action = action.strip().lower()

    if clean_action in ("accept", "accepted"):
        assignment.status = "accepted"
    elif clean_action in ("reject", "rejected", "decline", "declined"):
        assignment.status = "rejected"

    assignment.updated_at = func.now()

    try:
        db.commit()
    except Exception:
        db.rollback()

    return RedirectResponse(
        "/volunteers/dashboard#deployments",
        status_code=303
    )


@router.post("/volunteer/skills/update")
@router.post("/volunteers/skills/update")
async def update_volunteer_skills(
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
        logger.error("Failed to commit volunteer skills update: %s", exc)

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
        "/volunteers/dashboard#capabilities",
        status_code=303
    )
