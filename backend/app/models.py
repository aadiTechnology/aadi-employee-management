"""Employee Management data model. Every table carries tenant_id (the Aadi Identity company UUID) and a UUID primary key.

People, departments, roles and the audit log come from the organization kit (org_* tables). This file adds what is specific to employees:
designations and one profile per person."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "intern")


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Tenanted:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppUser(Tenanted, Base):
    """A person who has signed in. user_id is the Aadi Identity user id (claim sub)."""

    __tablename__ = "app_users"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id", name="uq_app_user"),)
    user_id: Mapped[str] = mapped_column(String(64))
    email: Mapped[str] = mapped_column(String(200), default="")
    name: Mapped[str] = mapped_column(String(200), default="")
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Designation(Tenanted, Base):
    __tablename__ = "designations"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_designation_name"),)
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(default=True)


class EmployeeProfile(Tenanted, Base):
    """The employee master record of one person (an org_members row). Deleting a person is never done: they are suspended, and the profile stays."""

    __tablename__ = "employee_profiles"
    __table_args__ = (UniqueConstraint("tenant_id", "member_id", name="uq_profile_member"),
                      UniqueConstraint("tenant_id", "employee_code", name="uq_profile_code"))
    member_id: Mapped[str] = mapped_column(String(36))  # org_members.id (checked in code: the kit's tables are created by a separate migration)
    employee_code: Mapped[str] = mapped_column(String(30))
    joining_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    employment_type: Mapped[str] = mapped_column(String(20), default="full_time")
    designation_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("designations.id"), nullable=True)
    work_location: Mapped[str] = mapped_column(String(120), default="")
    exit_date: Mapped[date | None] = mapped_column(Date, nullable=True)
