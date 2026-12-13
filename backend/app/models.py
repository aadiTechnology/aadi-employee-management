"""Employee Management data model. Every table carries tenant_id (the Aadi Identity company UUID) and a UUID primary key.

People, departments, roles and the audit log come from the organization kit (org_* tables). This file adds what is specific to employees:
designations and one profile per person."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "intern")
ATTENDANCE_STATUSES = ("present", "half_day", "absent")
DEFAULT_WEEKLY_OFF = "5,6"  # Saturday and Sunday (Monday is 0)
DEFAULT_TIMEZONE = "Asia/Kolkata"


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


class Holiday(Tenanted, Base):
    """A company holiday. Not a working day: it is not counted as absent and is not part of the working days of the month."""

    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("tenant_id", "holiday_date", name="uq_holiday_date"),)
    holiday_date: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(120))


class AttendanceSettings(Tenanted, Base):
    """One row per company: which weekdays are off every week, and the time zone that decides what "today" is."""

    __tablename__ = "attendance_settings"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_attendance_settings_tenant"),)
    weekly_off: Mapped[str] = mapped_column(String(20), default=DEFAULT_WEEKLY_OFF)
    timezone: Mapped[str] = mapped_column(String(60), default=DEFAULT_TIMEZONE)


class AttendanceRecord(Tenanted, Base):
    """One person's attendance for one day. A day with no record is "not marked"; payroll decides how to treat it."""

    __tablename__ = "attendance_records"
    __table_args__ = (UniqueConstraint("tenant_id", "member_id", "work_date", name="uq_attendance_day"),
                      Index("ix_attendance_tenant_date", "tenant_id", "work_date"))
    member_id: Mapped[str] = mapped_column(String(36))
    work_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))
    check_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    check_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source: Mapped[str] = mapped_column(String(12), default="manual")  # check_in (the button) or manual (marked by HR)
    note: Mapped[str] = mapped_column(String(300), default="")
    marked_by: Mapped[str] = mapped_column(String(200), default="")
