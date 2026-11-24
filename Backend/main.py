from pathlib import Path
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from Backend.database import create_tables
from Backend.auth import routes as auth_routes, protected
from Backend.routers import (
    emergency,
    chatbot,
    coordinator,
    volunteer,
    admin,
    profile,
    dashboards,
)

app = FastAPI(
    title="Community Disaster Volunteer Hub (CDVH)",
    description="API for AI-assisted disaster volunteer matching, deep learning triage, and coordination.",
    version="1.0.0"
)

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"
ASSETS_DIR = FRONTEND_DIR / "assets"
PAGES_DIR = FRONTEND_DIR / "pages"


@app.on_event("startup")
def startup():
    create_tables()


# Static File Mounts
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
app.mount("/pages", StaticFiles(directory=PAGES_DIR), name="pages")

app.include_router(emergency.router)
app.include_router(auth_routes.router)
app.include_router(protected.router)
app.include_router(chatbot.router)
app.include_router(coordinator.router)
app.include_router(volunteer.router)
app.include_router(admin.router)
app.include_router(profile.router)
app.include_router(dashboards.router)
