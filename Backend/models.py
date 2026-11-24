from datetime import date, time, datetime
from sqlalchemy import (
    Column, Integer, String, Boolean, Date, Time, Text, DateTime, Float, ForeignKey, func
)
from sqlalchemy.orm import relationship
from Backend.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), nullable=False, index=True)
    email = Column(String(255), unique=True, index=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)

    role = Column(String(50), nullable=False, default="volunteer", index=True)
    is_approved = Column(Boolean, default=False)
    profile_image = Column(String(255), nullable=True)

    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    phone = Column(String(20), nullable=True)
    district = Column(String(100), nullable=True)
    place = Column(String(100), nullable=True)
    address = Column(String(255), nullable=True)
    pincode = Column(String(20), nullable=True)

    date_of_birth = Column(Date, nullable=True)
    gender = Column(String(10), nullable=True)
    blood_group = Column(String(5), nullable=True)

    skill1 = Column(String(50), nullable=True)
    skill2 = Column(String(50), nullable=True)
    skill3 = Column(String(50), nullable=True)
    years_experience = Column(Integer, default=0)
    previous_experience = Column(Text, nullable=True)
    available_from = Column(Time, nullable=True)
    available_to = Column(Time, nullable=True)
    languages = Column(String(100), nullable=True)

    organization = Column(String(100), nullable=True)
    region = Column(String(100), nullable=True)
    admin_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    department = Column(String(100), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    created_disasters = relationship("Disaster", back_populates="creator", foreign_keys="[Disaster.created_by]")
    created_tasks = relationship("Task", back_populates="creator", foreign_keys="[Task.created_by]")
    assignments = relationship("Assignment", back_populates="volunteer", foreign_keys="[Assignment.volunteer_user_id]")
    supervised_assignments = relationship("Assignment", back_populates="assigner", foreign_keys="[Assignment.assigned_by]")

    @property
    def full_name(self) -> str:
        parts = [p.strip() for p in (self.first_name, self.last_name) if p and p.strip()]
        return " ".join(parts) if parts else (self.username or "Unknown")

    @property
    def skills(self) -> list:
        return [s.strip() for s in (self.skill1, self.skill2, self.skill3) if s and str(s).strip() and str(s).strip().lower() != "none"]

    @property
    def skills_list(self) -> list:
        return self.skills

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "is_approved": self.is_approved,
            "profile_image": self.profile_image,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "phone": self.phone,
            "district": self.district,
            "place": self.place,
            "address": self.address,
            "pincode": self.pincode,
            "skills": self.skills,
            "years_experience": self.years_experience or 0,
            "organization": self.organization,
            "region": self.region,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"


class Disaster(Base):
    __tablename__ = "disasters"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(150), nullable=False)
    disaster_type = Column(String(100), nullable=False)
    description = Column(Text, nullable=True)
    district = Column(String(100), nullable=True)
    place = Column(String(100), nullable=True)
    severity = Column(String(50), default="Medium")
    status = Column(String(50), default="Active", index=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    creator = relationship("User", back_populates="created_disasters", foreign_keys=[created_by])
    tasks = relationship("Task", back_populates="disaster", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "disaster_type": self.disaster_type,
            "description": self.description,
            "district": self.district,
            "place": self.place,
            "severity": self.severity,
            "status": self.status,
            "created_by": self.created_by,
            "task_count": len(self.tasks) if self.tasks else 0,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<Disaster {self.title}>"


class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True)
    disaster_id = Column(Integer, ForeignKey("disasters.id"), nullable=True, index=True)
    title = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    location = Column(String(150), nullable=True)
    urgency = Column(String(50), default="Active")
    status = Column(String(50), default="active", index=True)
    required_volunteer_count = Column(Integer, default=1)
    skills_required = Column(String(255), nullable=True)
    deadline = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    creator = relationship("User", back_populates="created_tasks", foreign_keys=[created_by])
    disaster = relationship("Disaster", back_populates="tasks")
    assignments = relationship("Assignment", back_populates="task", cascade="all, delete-orphan")

    @property
    def skills_list(self) -> list:
        if not self.skills_required:
            return []
        import re
        return [s.strip() for s in re.split(r"[,;|\n]+", self.skills_required) if s.strip()]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "disaster_id": self.disaster_id,
            "title": self.title,
            "description": self.description,
            "location": self.location,
            "urgency": self.urgency,
            "status": self.status,
            "required_volunteer_count": self.required_volunteer_count,
            "skills_required": self.skills_required,
            "skills_list": self.skills_list,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "created_by": self.created_by,
            "assigned_count": len(self.assignments) if self.assignments else 0,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def __repr__(self) -> str:
        return f"<Task {self.title} ({self.status})>"


class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False, index=True)
    volunteer_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    assigned_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    match_score = Column(Float, nullable=True)
    status = Column(String(50), default="assigned")
    assigned_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)

    task = relationship("Task", back_populates="assignments")
    volunteer = relationship("User", back_populates="assignments", foreign_keys=[volunteer_user_id])
    assigner = relationship("User", back_populates="supervised_assignments", foreign_keys=[assigned_by])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "volunteer_user_id": self.volunteer_user_id,
            "assigned_by": self.assigned_by,
            "match_score": self.match_score,
            "status": self.status,
            "assigned_at": self.assigned_at.isoformat() if self.assigned_at else None,
        }

    def __repr__(self) -> str:
        return f"<Assignment task={self.task_id} volunteer={self.volunteer_user_id}>"


Volunteer = User
