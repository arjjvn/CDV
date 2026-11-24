from typing import Optional
import logging

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from Backend.database_dependency import get_db
from Backend.models import User, Task, Assignment, Disaster
from Backend.ml_model import find_volunteer_matches
from Backend.routers.common import (
    templates,
    NO_CACHE_HEADERS,
    get_cookie_user,
    role_redirect,
    get_user_skills,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Coordinator"])


@router.get("/pages/coordinator-dashboard.html")
def redirect_coordinator_page():
    return RedirectResponse(url="/coordinator/dashboard", status_code=303, headers=NO_CACHE_HEADERS)


@router.get("/coordinator/dashboard", response_class=HTMLResponse)
async def coordinator_dashboard(
    request: Request,
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role != "coordinator" or not user.is_approved:
        return await role_redirect(user)

    skills = get_user_skills(user)

    if user.role == "admin":
        disasters = db.query(Disaster).order_by(Disaster.id.desc()).all()
        tasks = db.query(Task).order_by(Task.id.desc()).all()
    else:
        coord_place = (user.place or "").strip().lower()
        coord_district = (user.district or "").strip().lower()
        coord_region = (user.region or "").strip().lower()

        disaster_conditions = [Disaster.created_by == user.id]
        location_conditions = []

        if coord_place:
            location_conditions.extend([
                func.lower(Disaster.place) == coord_place,
                Disaster.place.ilike(f"%{coord_place}%")
            ])

        if coord_district:
            location_conditions.extend([
                func.lower(Disaster.district) == coord_district,
                Disaster.district.ilike(f"%{coord_district}%")
            ])

        if coord_region:
            location_conditions.extend([
                func.lower(Disaster.district) == coord_region,
                func.lower(Disaster.place) == coord_region
            ])

        if location_conditions:
            disaster_conditions.append(
                and_(
                    Disaster.created_by.is_(None),
                    or_(*location_conditions)
                )
            )

        disasters = (
            db.query(Disaster)
            .filter(or_(*disaster_conditions))
            .order_by(Disaster.id.desc())
            .all()
        )

        disaster_ids = [disaster.id for disaster in disasters]

        task_conditions = [Task.created_by == user.id]

        if disaster_ids:
            task_conditions.append(Task.disaster_id.in_(disaster_ids))

        if coord_place:
            task_conditions.append(Task.location.ilike(f"%{coord_place}%"))

        if coord_district:
            task_conditions.append(Task.location.ilike(f"%{coord_district}%"))

        if coord_region:
            task_conditions.append(Task.location.ilike(f"%{coord_region}%"))

        tasks = (
            db.query(Task)
            .filter(or_(*task_conditions))
            .order_by(Task.id.desc())
            .all()
        )

    volunteers = (
        db.query(User)
        .filter(User.role == "volunteer")
        .order_by(User.id.desc())
        .all()
    )

    active_tasks_count = sum(t.status == "active" for t in tasks)

    urgent_alerts_count = (
        sum(d.severity in ("Urgent", "High") for d in disasters)
        + sum(t.urgency in ("Urgent", "High") for t in tasks)
    )

    # Calculate ML volunteer matches for each task.
    task_matches = {}

    for task in tasks:
        active_assignments = [
            assignment
            for assignment in task.assignments
            if assignment.status != "rejected"
        ]

        if len(active_assignments) >= task.required_volunteer_count:
            task_matches[task.id] = []
            continue

        assigned_ids = [
            assignment.volunteer_user_id
            for assignment in task.assignments
        ]

        unassigned_volunteers = [
            volunteer
            for volunteer in volunteers
            if volunteer.is_approved and volunteer.id not in assigned_ids
        ]

        spots = max(
            1,
            task.required_volunteer_count - len(active_assignments)
        )

        try:
            result = await find_volunteer_matches(
                task=task,
                volunteers=unassigned_volunteers,
                city=None,
                top_n=min(5, spots)
            )
            task_matches[task.id] = result.get("matches", [])

        except Exception as exc:
            logger.warning(
                "Could not precalculate matches for task %s: %s",
                task.id,
                exc
            )
            task_matches[task.id] = []

    return templates.TemplateResponse(
        request=request,
        name="coordinator-dashboard.html",
        context={
            "user": user,
            "skills": skills,
            "tasks": tasks,
            "disasters": disasters,
            "volunteers": volunteers,
            "task_matches": task_matches,
            "active_tasks_count": active_tasks_count,
            "urgent_alerts_count": urgent_alerts_count,
        },
        headers=NO_CACHE_HEADERS
    )


@router.post("/coordinator/tasks/create")
async def create_task(
    request: Request,
    title: str = Form(...),
    description: str = Form(""),
    location: str = Form(""),
    urgency: str = Form("Active"),
    skills_required: str = Form(""),
    required_volunteer_count: int = Form(1),
    disaster_id: Optional[int] = Form(None),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        return await role_redirect(user)

    task = Task(
        disaster_id=disaster_id if disaster_id else None,
        title=title.strip(),
        description=description.strip(),
        location=location.strip(),
        urgency=urgency.strip(),
        skills_required=skills_required.strip(),
        required_volunteer_count=required_volunteer_count,
        status="active",
        created_by=user.id
    )

    db.add(task)

    try:
        db.commit()
    except Exception:
        db.rollback()

    return RedirectResponse(
        "/coordinator/dashboard#active-tasks",
        status_code=303
    )


@router.get("/coordinator/tasks/{task_id}/match")
async def get_task_volunteer_matches(
    task_id: int,
    request: Request,
    city: str = Query(default=None),
    top_n: int = Query(default=5, ge=1, le=50),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        raise HTTPException(status_code=401, detail="Authentication required.")

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        raise HTTPException(
            status_code=403,
            detail="You are not authorized to access volunteer matching."
        )

    task = db.query(Task).filter(Task.id == task_id).first()

    if not task:
        raise HTTPException(status_code=404, detail="Task not found.")

    active_assignments = [
        assignment
        for assignment in task.assignments
        if assignment.status != "rejected"
    ]

    assigned_count = len(active_assignments)
    required_count = task.required_volunteer_count

    if assigned_count >= required_count:
        return {
            "success": True,
            "task_id": task.id,
            "task_title": task.title,
            "quota_reached": True,
            "assigned_count": assigned_count,
            "required_count": required_count,
            "total_matches": 0,
            "city": city,
            "message": (
                f"Required volunteer quota reached "
                f"({assigned_count}/{required_count} deployed)."
            ),
            "matches": []
        }

    assigned_ids = [
        assignment.volunteer_user_id
        for assignment in task.assignments
    ]

    volunteer_query = db.query(User).filter(
        User.role == "volunteer",
        User.is_approved.is_(True)
    )

    if assigned_ids:
        volunteer_query = volunteer_query.filter(
            User.id.notin_(assigned_ids)
        )

    volunteers = volunteer_query.order_by(User.id.desc()).all()

    remaining_spots = max(1, required_count - assigned_count)
    effective_top_n = min(top_n, remaining_spots)

    try:
        result = await find_volunteer_matches(
            task=task,
            volunteers=volunteers,
            city=city,
            top_n=effective_top_n
        )

        return {
            "success": True,
            "task_id": task.id,
            "task_title": task.title,
            "quota_reached": False,
            "assigned_count": assigned_count,
            "required_count": required_count,
            "remaining_spots": remaining_spots,
            "total_matches": len(result["matches"]),
            "city": result["city"],
            "message": result["message"],
            "matches": result["matches"]
        }

    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    except Exception as exc:
        logger.exception("Volunteer matching API failed")
        raise HTTPException(
            status_code=500,
            detail="Volunteer matching failed. Check server logs."
        ) from exc


@router.post("/coordinator/tasks/{task_id}/status")
async def update_task_status(
    task_id: int,
    request: Request,
    new_status: str = Form(...),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        return await role_redirect(user)

    task = db.query(Task).filter(Task.id == task_id).first()

    if task:
        task.status = new_status.strip().lower()

        if new_status.lower() == "resolved":
            task.urgency = "Resolved"
        elif new_status.lower() == "active":
            task.urgency = "Active"

        try:
            db.commit()
        except Exception:
            db.rollback()

    return RedirectResponse(
        "/coordinator/dashboard#active-tasks",
        status_code=303
    )


@router.post("/coordinator/disasters/{disaster_id}/status")
async def update_disaster_status(
    disaster_id: int,
    request: Request,
    new_status: str = Form(...),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        return await role_redirect(user)

    disaster = db.query(Disaster).filter(Disaster.id == disaster_id).first()

    if disaster:
        disaster.status = new_status.strip().capitalize()

        try:
            db.commit()
        except Exception:
            db.rollback()

    return RedirectResponse(
        "/coordinator/dashboard#dl-alerts",
        status_code=303
    )


@router.post("/coordinator/tasks/{task_id}/delete")
async def delete_coordinator_task(
    task_id: int,
    request: Request,
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        return await role_redirect(user)

    task = db.query(Task).filter(Task.id == task_id).first()

    if task:
        db.query(Assignment).filter(
            Assignment.task_id == task.id
        ).delete(synchronize_session=False)

        db.delete(task)

        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.error("Failed to delete task %s: %s", task_id, exc)

    return RedirectResponse(
        "/coordinator/dashboard#active-tasks",
        status_code=303
    )


async def _do_task_assignment(
    user,
    task_id: int,
    volunteer_id: int,
    db: Session,
    match_score: float = None
):
    task = db.query(Task).filter(Task.id == task_id).first()
    volunteer = db.query(User).filter(
        User.id == volunteer_id,
        User.role == "volunteer"
    ).first()

    if task and volunteer:
        active_assignments = [
            assignment
            for assignment in task.assignments
            if assignment.status != "rejected"
        ]

        existing = db.query(Assignment).filter(
            Assignment.task_id == task.id,
            Assignment.volunteer_user_id == volunteer.id
        ).first()

        if existing and existing.status != "rejected":
            logger.info(
                "Volunteer %s already assigned to task %s",
                volunteer.id,
                task.id
            )
            return RedirectResponse(
                "/coordinator/dashboard#active-tasks",
                status_code=303
            )

        if (
            len(active_assignments) >= task.required_volunteer_count
            and not (existing and existing.status == "rejected")
        ):
            logger.warning(
                "Task %s required volunteer count (%s) already reached",
                task.id,
                task.required_volunteer_count
            )
            return RedirectResponse(
                "/coordinator/dashboard#active-tasks",
                status_code=303
            )

        score = float(match_score) if match_score is not None else 95.0

        if not existing:
            assignment = Assignment(
                task_id=task.id,
                volunteer_user_id=volunteer.id,
                assigned_by=user.id,
                match_score=score,
                status="pending"
            )
            db.add(assignment)
        else:
            existing.status = "pending"
            existing.assigned_by = user.id
            existing.match_score = score
            existing.updated_at = func.now()

        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.error("Failed to save task assignment: %s", exc)

    return RedirectResponse(
        "/coordinator/dashboard#active-tasks",
        status_code=303
    )


@router.post("/coordinator/tasks/assign")
async def assign_volunteer_to_task(
    request: Request,
    task_id: int = Form(...),
    volunteer_id: int = Form(...),
    match_score: Optional[float] = Form(None),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        return await role_redirect(user)

    return await _do_task_assignment(
        user, task_id, volunteer_id, db, match_score
    )


@router.post("/coordinator/tasks/{task_id}/assign")
async def assign_volunteer_to_task_path(
    task_id: int,
    request: Request,
    volunteer_id: int = Form(...),
    match_score: Optional[float] = Form(None),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role not in ("coordinator", "admin") or not user.is_approved:
        return await role_redirect(user)

    return await _do_task_assignment(
        user, task_id, volunteer_id, db, match_score
    )


@router.post("/coordinator/volunteers/{volunteer_id}/skills")
async def update_volunteer_skills_by_coordinator(
    volunteer_id: int,
    request: Request,
    skill1: Optional[str] = Form(None),
    skill2: Optional[str] = Form(None),
    skill3: Optional[str] = Form(None),
    years_experience: Optional[int] = Form(None),
    db: Session = Depends(get_db)
):
    user, redirect_response = await get_cookie_user(request, db)

    if redirect_response:
        return redirect_response

    if user.role != "admin" or not user.is_approved:
        raise HTTPException(
            status_code=403,
            detail="Forbidden: Coordinators are not permitted to edit volunteer skills."
        )

    volunteer = db.query(User).filter(
        User.id == volunteer_id,
        User.role == "volunteer"
    ).first()

    if not volunteer:
        raise HTTPException(status_code=404, detail="Volunteer not found.")

    volunteer.skill1 = skill1.strip() if skill1 and skill1.strip() else None
    volunteer.skill2 = skill2.strip() if skill2 and skill2.strip() else None
    volunteer.skill3 = skill3.strip() if skill3 and skill3.strip() else None

    if years_experience is not None:
        volunteer.years_experience = max(0, min(60, years_experience))

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("Failed to update volunteer skills by coordinator: %s", exc)

    return RedirectResponse(
        "/coordinator/dashboard#volunteer-pool",
        status_code=303
    )


@router.post("/coordinator/field-report")
async def handle_coordinator_field_report(
    request: Request,
    location: str = Form(""),
    situation: str = Form("Field Ops"),
    notes: str = Form(""),
    db: Session = Depends(get_db)
):
    user, _ = await get_cookie_user(request, db)
    user_id = user.id if user else None
    district = user.district if user and user.district else "Kerala"

    combined_desc = f"[Field Report - {situation}] {notes} (Sector: {location})"
    try:
        from Backend.dl_model import understand_message_sync
        analysis = understand_message_sync(combined_desc)
        new_disaster = Disaster(
            title=f"Field Report: {situation} at {location or 'Kerala'}",
            description=combined_desc,
            disaster_type=analysis.get("disaster", "Emergency").capitalize(),
            severity=analysis.get("urgency", "Medium").capitalize(),
            status="Active",
            place=location or "Kerala",
            district=district,
            created_by=user_id,
        )
        db.add(new_disaster)
        db.commit()
    except Exception as e:
        logger.error("Failed to log coordinator field report: %s", e)
        db.rollback()

    return RedirectResponse(url="/coordinator/dashboard#reports", status_code=303, headers=NO_CACHE_HEADERS)
