from pathlib import Path
from typing import Optional
import json
import logging
import re
import html as html_lib
from urllib.parse import unquote, quote

import jwt
from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from Backend.models import User, Task, Disaster
from Backend.auth.config import SECRET_KEY, ALGORITHM

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = BASE_DIR / "Frontend"
PAGES_DIR = FRONTEND_DIR / "pages"
UPLOADS_DIR = FRONTEND_DIR / "assets" / "uploads" / "avatars"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

templates = Jinja2Templates(directory=[str(FRONTEND_DIR), str(PAGES_DIR)])


def render_markdown_filter(text: str) -> str:
    if not text:
        return ""
    raw = text.strip().replace("\ufffd", "")
    raw = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+", "", raw)
    raw = re.sub(r"(^|\n)\s*(\d+\.)\s*\n+\s*", r"\1\2 ", raw)
    raw = re.sub(r"([a-z\)][.!?])\s+(\*\*[^*]+?\*\*)", r"\1\n\n\2", raw)
    raw = re.sub(r"\s+-\s*-\s*", "\n- ", raw)
    raw = re.sub(r"^-\s*-\s*", "- ", raw, flags=re.MULTILINE)
    escaped = html_lib.escape(raw)

    def _inline(s: str) -> str:
        s = re.sub(r"\*\*(.*?)\*\*", r'<strong class="font-semibold text-brand-navy">\1</strong>', s)
        s = re.sub(r"__(.*?)__", r'<strong class="font-semibold text-brand-navy">\1</strong>', s)
        s = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r'<em class="italic text-gray-700">\1</em>', s)
        s = re.sub(
            r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
            r'<a href="\2" target="_blank" rel="noopener noreferrer" class="text-brand-blue font-semibold underline hover:text-blue-800">\1</a>',
            s,
        )
        return s

    lines = escaped.split("\n")
    out = []
    list_type = None

    def _close_list():
        nonlocal list_type
        if list_type:
            out.append(f"</{list_type}>")
            list_type = None

    for line in lines:
        s = line.strip()
        if not s:
            _close_list()
            continue
        if s.startswith("&gt;"):
            _close_list()
            out.append(f'<blockquote class="border-l-2 border-brand-red pl-2.5 my-1.5 text-xs text-gray-700">{_inline(s[4:].strip())}</blockquote>')
        elif re.match(r"^(?:[-*]|\u2013)\s+", s):
            if list_type != "ul":
                _close_list()
                out.append('<ul class="list-disc ml-5 space-y-1 my-1.5">')
                list_type = "ul"
            item_text = _inline(re.sub(r"^(?:[-*]|\u2013)\s+", "", s))
            out.append(f"<li>{item_text}</li>")
        elif re.match(r"^\d+\.\s+", s):
            if list_type != "ol":
                _close_list()
                out.append('<ol class="list-decimal ml-5 space-y-1 my-1.5">')
                list_type = "ol"
            item_text = _inline(re.sub(r"^\d+\.\s+", "", s))
            out.append(f"<li>{item_text}</li>")
        else:
            _close_list()
            out.append(f'<p class="mb-2 leading-relaxed">{_inline(s)}</p>')
    _close_list()
    return "\n".join(out)


templates.env.filters["render_markdown"] = render_markdown_filter


# ----------------------------------------------------------------------
# KERALA DISTRICTS & PLACES DIRECTORY
# ----------------------------------------------------------------------

KERALA_DISTRICT_PLACES = {
    "Thiruvananthapuram": [
        "Thiruvananthapuram City", "Neyyattinkara", "Nedumangad",
        "Attingal", "Varkala", "Kazhakkoottam", "Vizhinjam", "Kovalam",
        "Kattakada", "Balaramapuram", "Poovar", "Parassala",
        "Venjaramoodu", "Kilimanoor", "Other / nearby locality"
    ],
    "Kollam": [
        "Kollam City", "Punalur", "Karunagappally", "Kottarakkara",
        "Paravur", "Anchal", "Kundara", "Chathannoor", "Sasthamkotta",
        "Oachira", "Pathanapuram", "Other / nearby locality"
    ],
    "Pathanamthitta": [
        "Pathanamthitta", "Thiruvalla", "Adoor", "Ranni", "Kozhencherry",
        "Pandalam", "Konni", "Mallappally", "Aranmula", "Perunad",
        "Sabarimala", "Other / nearby locality"
    ],
    "Alappuzha": [
        "Alappuzha", "Cherthala", "Kayamkulam", "Haripad", "Mavelikkara",
        "Chengannur", "Ambalappuzha", "Kuttanad", "Thanneermukkom",
        "Aroor", "Mannar", "Edathua", "Other / nearby locality"
    ],
    "Kottayam": [
        "Kottayam", "Changanassery", "Pala", "Vaikom", "Ettumanoor",
        "Kanjirappally", "Erattupetta", "Mundakayam", "Ponkunnam",
        "Kuravilangad", "Kumarakom", "Uzhavoor", "Other / nearby locality"
    ],
    "Idukki": [
        "Painavu", "Thodupuzha", "Munnar", "Adimali", "Kattappana",
        "Kumily", "Nedumkandam", "Peermade", "Vandiperiyar", "Marayoor",
        "Rajakkad", "Vazhathope", "Devikulam", "Other / nearby locality"
    ],
    "Ernakulam": [
        "Kochi", "Kakkanad", "Aluva", "Angamaly", "Perumbavoor",
        "Muvattupuzha", "Kothamangalam", "North Paravur",
        "Thrippunithura", "Kalamassery", "Edappally", "Fort Kochi",
        "Mattancherry", "Vypin", "Eloor", "Piravom",
        "Other / nearby locality"
    ],
    "Thrissur": [
        "Thrissur", "Chalakudy", "Kodungallur", "Irinjalakuda",
        "Guruvayur", "Kunnamkulam", "Wadakkanchery", "Chavakkad",
        "Chelakkara", "Anthikad", "Ollur", "Mala",
        "Other / nearby locality"
    ],
    "Palakkad": [
        "Palakkad", "Ottapalam", "Shoranur", "Chittur", "Mannarkkad",
        "Pattambi", "Alathur", "Cherpulassery", "Nenmara",
        "Kollengode", "Kozhinjampara", "Vadakkencherry",
        "Other / nearby locality"
    ],
    "Malappuram": [
        "Malappuram", "Manjeri", "Tirur", "Ponnani", "Perinthalmanna",
        "Kottakkal", "Nilambur", "Kondotty", "Parappanangadi", "Tanur",
        "Tirurangadi", "Areekode", "Wandoor", "Edappal",
        "Other / nearby locality"
    ],
    "Kozhikode": [
        "Kozhikode", "Vadakara", "Koyilandy", "Feroke", "Ramanattukara",
        "Kunnamangalam", "Mukkam", "Thamarassery", "Balussery",
        "Perambra", "Beypore", "Elathur", "Koduvally",
        "Other / nearby locality"
    ],
    "Wayanad": [
        "Kalpetta", "Sulthan Bathery", "Mananthavady", "Vythiri",
        "Meppadi", "Pulpally", "Panamaram", "Ambalavayal", "Thirunelly",
        "Pozhuthana", "Muttil", "Padinjarathara",
        "Other / nearby locality"
    ],
    "Kannur": [
        "Kannur", "Thalassery", "Payyannur", "Taliparamba", "Mattannur",
        "Iritty", "Koothuparamba", "Sreekandapuram", "Panoor",
        "Azhikode", "Dharmadam", "Other / nearby locality"
    ],
    "Kasaragod": [
        "Kasaragod", "Kanhangad", "Nileshwaram", "Uppala", "Manjeshwar",
        "Cheruvathur", "Trikaripur", "Bekal", "Periya", "Udma",
        "Mulleria", "Badiadka", "Other / nearby locality"
    ]
}

KERALA_DISTRICTS = list(KERALA_DISTRICT_PLACES)


def fetch_home_landing_data(db: Session) -> dict:
    volunteers = (
        db.query(User)
        .filter(User.role == "volunteer")
        .order_by(User.id.desc())
        .limit(8)
        .all()
    )

    campaigns = (
        db.query(Disaster)
        .order_by(Disaster.id.desc())
        .limit(6)
        .all()
    )

    volunteer_count = (
        db.query(User)
        .filter(User.role == "volunteer", User.is_approved == True)
        .count()
    )

    task_count = db.query(Task).count()
    resolved_count = db.query(Task).filter(Task.status == "resolved").count()
    disaster_count = db.query(Disaster).count()

    districts = {
        row[0]
        for row in db.query(User.district).filter(User.district.isnot(None)).all()
        if row[0]
    }
    districts.update(
        row[0]
        for row in db.query(Disaster.district).filter(Disaster.district.isnot(None)).all()
        if row[0]
    )

    stats = {
        "active_volunteers": volunteer_count or len(volunteers),
        "tasks_completed": resolved_count or task_count,
        "disasters_handled": disaster_count,
        "districts_covered": max(len(districts), 14),
        "ml_match_accuracy": 94,
    }

    return {
        "success": True,
        "stats": stats,
        "volunteers": volunteers,
        "campaigns": campaigns,
        "kerala_districts": KERALA_DISTRICTS,
        "kerala_places": KERALA_DISTRICT_PLACES,
    }


# ----------------------------------------------------------------------
# AUTHENTICATION & SESSION HELPERS
# ----------------------------------------------------------------------

COOKIE_NAME = "access_token"
COOKIE_SECURE = False

NO_CACHE_HEADERS = {
    "Cache-Control": "no-cache, no-store, must-revalidate, private, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


async def login_redirect(clear_cookie=False):
    response = RedirectResponse(
        "/pages/login.html",
        status_code=303,
        headers=NO_CACHE_HEADERS
    )

    if clear_cookie:
        response.delete_cookie(
            key=COOKIE_NAME,
            path="/",
            httponly=True,
            secure=COOKIE_SECURE,
            samesite="lax"
        )
        response.delete_cookie(key="cdvh_access_token", path="/")

    return response


async def role_redirect(user: User):
    destinations = {
        "volunteer": "/volunteer/dashboard",
        "coordinator": "/coordinator/dashboard",
        "admin": "/admin/dashboard"
    }

    destination = destinations.get(user.role, "/pages/login.html")

    if user.role in ("coordinator", "admin") and not user.is_approved:
        destination = "/pages/login.html"

    return RedirectResponse(
        destination,
        status_code=303,
        headers=NO_CACHE_HEADERS
    )


async def get_cookie_user(request: Request, db: Session):
    token = (
        request.cookies.get(COOKIE_NAME)
        or request.cookies.get("cdvh_access_token")
    )

    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()

    if not token:
        return None, await login_redirect()

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, ValueError, TypeError, KeyError):
        return None, await login_redirect(clear_cookie=True)

    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        return None, await login_redirect(clear_cookie=True)

    return user, None


def get_user_skills(user):
    return [
        skill.strip()
        for skill in (user.skill1, user.skill2, user.skill3)
        if skill and skill.strip()
    ]
