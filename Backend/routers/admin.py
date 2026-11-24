import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from Backend.database_dependency import get_db
from Backend.models import User, Task, Assignment, Disaster
from Backend.routers.common import (
    templates,
    NO_CACHE_HEADERS,
    get_cookie_user,
    role_redirect,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Admin"])


@router.get("/pages/admin-dashboard.html")
def redirect_admin_page():
    return RedirectResponse(url="/admin/dashboard", status_code=303, headers=NO_CACHE_HEADERS)


@router.get("/admin/dashboard", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role != "admin" or not user.is_approved:
        return await role_redirect(user)

    total_users = db.query(User).count()
    total_volunteers = db.query(User).filter(
        User.role == "volunteer"
    ).count()
    total_coordinators = db.query(User).filter(
        User.role == "coordinator"
    ).count()

    pending_coordinators = (
        db.query(User)
        .filter(
            User.role == "coordinator",
            User.is_approved.is_(False)
        )
        .order_by(User.id)
        .all()
    )

    all_users = db.query(User).order_by(User.id.desc()).all()

    accounts = [
        {
            "id": account.id,
            "username": account.username,
            "first_name": account.first_name,
            "last_name": account.last_name,
            "email": account.email,
            "role": account.role,
            "is_approved": account.is_approved,
            "district": account.district,
            "skill1": account.skill1,
            "skill2": account.skill2,
            "skill3": account.skill3,
            "profile_image": account.profile_image
        }
        for account in all_users
    ]

    return templates.TemplateResponse(
        request=request,
        name="admin-dashboard.html",
        context={
            "user": user,
            "total_users": total_users,
            "total_volunteers": total_volunteers,
            "total_coordinators": total_coordinators,
            "pending_coordinators": pending_coordinators,
            "accounts": accounts,
        },
        headers=NO_CACHE_HEADERS
    )


@router.post("/admin/users/{user_id}/approve")
async def approve_coordinator(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    admin, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if admin.role != "admin" or not admin.is_approved:
        return await role_redirect(admin)

    coordinator = db.query(User).filter(User.id == user_id).first()

    if coordinator and coordinator.role == "coordinator":
        coordinator.is_approved = True

        try:
            db.commit()
        except Exception:
            db.rollback()

    return RedirectResponse("/admin/dashboard", status_code=303)


@router.post("/admin/users/{user_id}/reject")
async def reject_coordinator(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    admin, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if admin.role != "admin" or not admin.is_approved:
        return await role_redirect(admin)

    coordinator = db.query(User).filter(
        User.id == user_id,
        User.role == "coordinator",
        User.is_approved.is_(False)
    ).first()

    if coordinator:
        db.delete(coordinator)

        try:
            db.commit()
        except Exception:
            db.rollback()
            raise

    return RedirectResponse(
        "/admin/dashboard#approvals",
        status_code=303
    )


@router.post("/admin/users/{user_id}/delete")
async def delete_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    admin, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if admin.role != "admin" or not admin.is_approved:
        return await role_redirect(admin)

    target_user = db.query(User).filter(User.id == user_id).first()

    if target_user and target_user.id != admin.id:
        try:
            # Safely handle foreign key relationships before deleting the account
            db.query(Assignment).filter(Assignment.volunteer_user_id == target_user.id).delete(synchronize_session=False)
            db.query(Assignment).filter(Assignment.assigned_by == target_user.id).update({Assignment.assigned_by: None}, synchronize_session=False)
            db.query(Task).filter(Task.created_by == target_user.id).update({Task.created_by: None}, synchronize_session=False)
            db.query(Disaster).filter(Disaster.created_by == target_user.id).update({Disaster.created_by: None}, synchronize_session=False)
            db.query(User).filter(User.admin_id == target_user.id).update({User.admin_id: None}, synchronize_session=False)

            db.delete(target_user)
            db.commit()
            logger.info("Admin %s deleted user account %s (%s)", admin.id, target_user.id, target_user.email)
        except Exception as exc:
            db.rollback()
            logger.error("Failed to delete user %s: %s", user_id, exc)

    return RedirectResponse(
        "/admin/dashboard#user-management",
        status_code=303
    )
