from typing import Optional
from datetime import datetime
import logging
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from Backend.database_dependency import get_db
from Backend.models import User
from Backend.auth.routes import verify_password, hash_password, create_access_token
from Backend.routers.emergency import report_emergency_endpoint
from Backend.routers.common import (
    FRONTEND_DIR,
    templates,
    KERALA_DISTRICTS,
    KERALA_DISTRICT_PLACES,
    NO_CACHE_HEADERS,
    fetch_home_landing_data,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Home"])


# ----------------------------------------------------------------------
# 1. PUBLIC LANDING & EMERGENCY REPORTING
# ----------------------------------------------------------------------

@router.get("/")
def home(
    request: Request,
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    try:
        data = fetch_home_landing_data(db)

        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "request": request,
                "stats": data.get("stats", {}),
                "volunteers": data.get("volunteers", []),
                "campaigns": data.get("campaigns", []),
                "kerala_districts": data.get("kerala_districts", []),
                "kerala_places": data.get("kerala_places", {}),
                "report_status": status,
            }
        )
    except Exception as e:
        logger.warning("Could not render dynamic index.html via Jinja: %s", e)
        return FileResponse(FRONTEND_DIR / "index.html")


@router.post("/report")
@router.post("/emergency/report")
@router.post("/api/emergency/report")
async def handle_home_emergency_report(
    request: Request,
    db: Session = Depends(get_db)
):
    """Processes public emergency distress alerts from index.html form or API using Python DL pipeline."""
    content_type = request.headers.get("content-type", "")
    accept_header = request.headers.get("accept", "")
    is_api = "application/json" in content_type or "application/json" in accept_header or request.url.path.startswith("/api/")

    try:
        result = await report_emergency_endpoint(request=request, db=db)
        if is_api:
            return result
    except HTTPException:
        if is_api:
            raise
    except Exception as exc:
        logger.error("Failed to process emergency report: %s", exc)
        if is_api:
            raise HTTPException(status_code=500, detail="Failed to process emergency report.")

    return RedirectResponse(url="/?status=reported#heroEmergencyForm", status_code=303)


# ----------------------------------------------------------------------
# 2. AUTHENTICATION & REGISTRATION HANDLERS
# ----------------------------------------------------------------------

@router.get("/login")
@router.get("/pages/login.html")
def render_login_page(
    request: Request,
    mode: Optional[str] = Query("login"),
    tab: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    msg: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    current_mode = (tab or mode or "login").lower()
    remembered_cookie = request.cookies.get("cdvh_remember_user")
    remembered_user = unquote(remembered_cookie) if remembered_cookie else ""

    return templates.TemplateResponse(
        request=request,
        name="pages/login.html",
        context={
            "request": request,
            "mode": current_mode,
            "error": error,
            "msg": msg,
            "kerala_districts": KERALA_DISTRICTS,
            "kerala_places": KERALA_DISTRICT_PLACES,
            "remembered_user": remembered_user,
        },
        headers=NO_CACHE_HEADERS
    )


@router.post("/login")
@router.post("/pages/login.html")
async def handle_login(
    request: Request,
    username_or_email: str = Form(...),
    password: str = Form(...),
    role: str = Form("volunteer"),
    remember: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    identifier = username_or_email.strip().lower()
    user = (
        db.query(User)
        .filter(or_(func.lower(User.email) == identifier, func.lower(User.username) == identifier))
        .first()
    )

    if not user or not verify_password(password, user.hashed_password):
        err = quote("Invalid username/email or password. Please try again.")
        return RedirectResponse(url=f"/pages/login.html?mode=login&error={err}", status_code=303, headers=NO_CACHE_HEADERS)

    if user.role != role:
        err = quote(f"Role mismatch. This account is registered as '{user.role}'. Please select '{user.role.title()}'.")
        return RedirectResponse(url=f"/pages/login.html?mode=login&error={err}", status_code=303, headers=NO_CACHE_HEADERS)

    if user.role in ("coordinator", "admin") and not user.is_approved:
        err = quote("Account pending approval. Please contact an administrator.")
        return RedirectResponse(url=f"/pages/login.html?mode=login&error={err}", status_code=303, headers=NO_CACHE_HEADERS)

    # Success: Create session token & set cookies
    token = create_access_token(user)
    role_dests = {
        "volunteer": "/volunteers/dashboard",
        "coordinator": "/coordinator/dashboard",
        "admin": "/admin/dashboard"
    }
    destination = role_dests.get(user.role, "/volunteers/dashboard")

    cookie_max_age = 30 * 86400 if remember else None

    res = RedirectResponse(url=destination, status_code=303, headers=NO_CACHE_HEADERS)
    res.set_cookie(key="access_token", value=token, httponly=True, samesite="lax", path="/", max_age=cookie_max_age)
    res.set_cookie(key="cdvh_access_token", value=token, path="/", max_age=cookie_max_age)
    res.set_cookie(key="cdvh_user_role", value=user.role, path="/", max_age=cookie_max_age)

    if remember:
        res.set_cookie(key="cdvh_remember_user", value=quote(identifier), max_age=30 * 86400, path="/")
    else:
        res.delete_cookie(key="cdvh_remember_user", path="/")

    return res


@router.post("/register")
async def handle_register(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    username: Optional[str] = Form(None),
    role: str = Form("volunteer"),
    first_name: Optional[str] = Form(None),
    last_name: Optional[str] = Form(None),
    phone: Optional[str] = Form(None),
    district: Optional[str] = Form(None),
    place: Optional[str] = Form(None),
    address: Optional[str] = Form(None),
    pincode: Optional[str] = Form(None),
    blood_group: Optional[str] = Form(None),
    gender: Optional[str] = Form(None),
    date_of_birth: Optional[str] = Form(None),
    skill1: Optional[str] = Form(None),
    skill2: Optional[str] = Form(None),
    skill3: Optional[str] = Form(None),
    years_experience: Optional[int] = Form(None),
    previous_experience: Optional[str] = Form(None),
    available_from: Optional[str] = Form(None),
    available_to: Optional[str] = Form(None),
    languages: Optional[str] = Form(None),
    organization: Optional[str] = Form(None),
    region: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    norm_email = email.strip().lower()
    norm_user = (username.strip().lower() if username and username.strip() else norm_email.split("@")[0].strip())

    existing = (
        db.query(User)
        .filter(or_(func.lower(User.email) == norm_email, func.lower(User.username) == norm_user))
        .first()
    )
    if existing:
        err = quote("An account with this username or email already exists.")
        return RedirectResponse(url=f"/pages/login.html?mode=register&error={err}", status_code=303, headers=NO_CACHE_HEADERS)

    af_time = None
    at_time = None
    dob_date = None

    if date_of_birth and date_of_birth.strip():
        try:
            dob_date = datetime.strptime(date_of_birth.strip(), "%Y-%m-%d").date()
        except Exception:
            pass

    if available_from:
        try:
            af_time = datetime.strptime(available_from.strip(), "%H:%M").time()
        except Exception:
            pass
    if available_to:
        try:
            at_time = datetime.strptime(available_to.strip(), "%H:%M").time()
        except Exception:
            pass

    is_appr = (role == "volunteer")

    new_user = User(
        username=norm_user,
        email=norm_email,
        hashed_password=hash_password(password),
        role=role,
        is_approved=is_appr,
        first_name=first_name.strip() if first_name else None,
        last_name=last_name.strip() if last_name else None,
        phone=phone.strip() if phone else None,
        district=district.strip() if district else None,
        place=place.strip() if place else None,
        address=address.strip() if address else None,
        pincode=pincode.strip() if pincode else None,
        date_of_birth=dob_date,
        blood_group=blood_group.strip() if blood_group else None,
        gender=gender.strip() if gender else None,
        skill1=skill1.strip() if skill1 else None,
        skill2=skill2.strip() if skill2 else None,
        skill3=skill3.strip() if skill3 else None,
        years_experience=years_experience if years_experience is not None else 0,
        previous_experience=previous_experience.strip() if previous_experience else None,
        available_from=af_time,
        available_to=at_time,
        languages=languages.strip() if languages else None,
        organization=organization.strip() if organization else None,
        region=region.strip() if region else None,
    )

    db.add(new_user)
    try:
        db.commit()
        db.refresh(new_user)
    except Exception as exc:
        db.rollback()
        err = quote(f"Registration failed: {str(exc)}")
        return RedirectResponse(url=f"/pages/login.html?mode=register&error={err}", status_code=303, headers=NO_CACHE_HEADERS)

    if role == "volunteer":
        token = create_access_token(new_user)
        res = RedirectResponse(url="/volunteers/dashboard", status_code=303, headers=NO_CACHE_HEADERS)
        res.set_cookie(key="access_token", value=token, httponly=True, samesite="lax", path="/")
        res.set_cookie(key="cdvh_access_token", value=token, path="/")
        res.set_cookie(key="cdvh_user_role", value="volunteer", path="/")
        return res
    else:
        msg = quote("Registration submitted successfully! Coordinator accounts require administrator approval before logging in.")
        return RedirectResponse(url=f"/pages/login.html?mode=login&msg={msg}", status_code=303, headers=NO_CACHE_HEADERS)


@router.get("/logout")
@router.post("/logout")
@router.get("/auth/logout")
@router.post("/auth/logout")
def root_logout():
    res = RedirectResponse(url="/pages/login.html", status_code=303, headers=NO_CACHE_HEADERS)
    res.delete_cookie(key="access_token", path="/", httponly=True, samesite="lax")
    res.delete_cookie(key="cdvh_access_token", path="/")
    res.delete_cookie(key="cdvh_user_role", path="/")
    res.headers["Clear-Site-Data"] = '"cache", "cookies", "storage"'
    return res


# ----------------------------------------------------------------------
# 3. PUBLIC HOMEPAGE DATA API
# ----------------------------------------------------------------------

@router.get("/api/home/data")
@router.get("/api/home/details")
async def get_home_page_data(db: Session = Depends(get_db)):
    """Public API for homepage data, campaigns, volunteers, and stats."""
    raw = fetch_home_landing_data(db)
    serialized_volunteers = []
    for v in raw.get("volunteers", []):
        serialized_volunteers.append({
            "id": v.id,
            "first_name": v.first_name,
            "last_name": v.last_name,
            "username": v.username,
            "place": v.place,
            "district": v.district,
            "skill1": v.skill1,
            "skill2": v.skill2,
            "skill3": v.skill3,
            "years_experience": v.years_experience,
            "blood_group": v.blood_group,
            "profile_image": v.profile_image,
            "is_approved": v.is_approved
        })
    serialized_campaigns = []
    for c in raw.get("campaigns", []):
        serialized_campaigns.append({
            "id": c.id,
            "title": c.title,
            "disaster_type": c.disaster_type,
            "severity": c.severity,
            "status": c.status,
            "place": c.place,
            "district": c.district,
            "description": c.description,
            "created_at": c.created_at.isoformat() if getattr(c, 'created_at', None) else None
        })
    return {
        "success": True,
        "stats": raw.get("stats", {}),
        "volunteers": serialized_volunteers,
        "campaigns": serialized_campaigns,
        "kerala_districts": raw.get("kerala_districts", []),
        "kerala_places": raw.get("kerala_places", {}),
    }
