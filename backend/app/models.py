"""Employee Management data model. Every table carries tenant_id (the Aadi Identity company UUID) and a UUID primary key.

People, departments, roles and the audit log come from the organization kit (org_* tables). This file adds what is specific to employees:
designations and one profile per person."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from decimal import Decimal

from aadi_org.uiconfig import build_ui_model
from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Integer, ForeignKey, Index, Numeric, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "intern")
ATTENDANCE_STATUSES = ("present", "half_day", "absent")
LEAVE_STATUSES = ("pending", "approved", "rejected", "cancelled")
DEFAULT_PAID_LEAVE_DAYS = 18
DEFAULT_WEEKLY_OFF = "6"  # Sunday (Monday is 0): the work week is Monday to Saturday
DEFAULT_WORK_START = "09:00"
DEFAULT_WORK_END = "19:00"
DEFAULT_LUNCH_MINUTES = 60  # the standard lunch and tea time: not recorded, taken off the target hours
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
    company_name: Mapped[str] = mapped_column(String(120), default="")  # printed on payslips
    work_start: Mapped[str] = mapped_column(String(5), default=DEFAULT_WORK_START)  # HH:MM in the company's time zone
    work_end: Mapped[str] = mapped_column(String(5), default=DEFAULT_WORK_END)
    lunch_minutes: Mapped[int] = mapped_column(Integer, default=DEFAULT_LUNCH_MINUTES)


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
    checkout_note: Mapped[str] = mapped_column(String(300), default="")  # why the person left before the full working hours


class AttendanceBreak(Tenanted, Base):
    """A short break during the working day (start, end, note). An open break has no end yet. Break time is taken off the hours worked."""

    __tablename__ = "attendance_breaks"
    __table_args__ = (Index("ix_breaks_tenant_member_date", "tenant_id", "member_id", "work_date"),)
    member_id: Mapped[str] = mapped_column(String(36))
    work_date: Mapped[date] = mapped_column(Date)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")


class AttendanceCorrection(Tenanted, Base):
    """An employee's request to correct one day of their own attendance. The system-captured times (what the record held when the request was made) are kept
    in the orig_* columns and never change, so the approver sees both versions and the history stays after the day is corrected. Breaks are lists of
    {"start": "HH:MM", "end": "HH:MM", "note": ""} in the company's time zone."""

    __tablename__ = "attendance_corrections"
    __table_args__ = (Index("ix_corrections_tenant_member_date", "tenant_id", "member_id", "work_date"), Index("ix_corrections_tenant_status", "tenant_id", "status"))
    member_id: Mapped[str] = mapped_column(String(36))
    work_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending, approved, rejected, withdrawn
    orig_exists: Mapped[bool] = mapped_column(Boolean, default=False)
    orig_status: Mapped[str] = mapped_column(String(12), default="")
    orig_check_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    orig_check_out: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    orig_breaks: Mapped[list] = mapped_column(JSON, default=list)
    new_check_in: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    new_check_out: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    new_breaks: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(String(300), default="")
    decided_by: Mapped[str] = mapped_column(String(200), default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str] = mapped_column(String(500), default="")


class LeaveType(Tenanted, Base):
    """A kind of leave. A paid type has a yearly allowance of days; an unpaid type has none (it is not limited, and payroll reduces salary for it)."""

    __tablename__ = "leave_types"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_leave_type_name"),)
    name: Mapped[str] = mapped_column(String(80))
    paid: Mapped[bool] = mapped_column(Boolean, default=True)
    yearly_days: Mapped[float] = mapped_column(Float, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # How the allowance works: "yearly" (all of yearly_days at once), "monthly" (a twelfth is earned each month from January or the joining month; unused days
    # lapse on 31 December) or "event" (yearly_days is the most for one occasion such as a wedding or a birth, and it does not reset each year).
    accrual: Mapped[str] = mapped_column(String(10), default="yearly")
    calendar_days: Mapped[bool] = mapped_column(Boolean, default=False)  # count every day (maternity weeks), not only working days
    max_events: Mapped[int] = mapped_column(Integer, default=0)  # "event": how many occasions in the whole employment; 0 = no limit
    event_months: Mapped[int] = mapped_column(Integer, default=0)  # "event": the leave must fall within this many months after the event date; 0 = no date asked


class LeaveRequest(Tenanted, Base):
    """One request for leave. days is counted when the request is made (working days only: not weekly offs, not holidays) and kept as it was;
    year_split divides those days by calendar year so the yearly balance stays right for a request that spans New Year."""

    __tablename__ = "leave_requests"
    __table_args__ = (Index("ix_leave_member_dates", "tenant_id", "member_id", "start_date"),)
    member_id: Mapped[str] = mapped_column(String(36))
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("leave_types.id"))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    half_day: Mapped[bool] = mapped_column(Boolean, default=False)
    days: Mapped[float] = mapped_column(Float)
    year_split: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(String(500), default="")
    status: Mapped[str] = mapped_column(String(12), default="pending")
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    decided_by: Mapped[str] = mapped_column(String(200), default="")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str] = mapped_column(String(500), default="")


class Notification(Tenanted, Base):
    """An in-app notice for one person. Email and push (later sprints) are sent from the same place the notice is created."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notification_member", "tenant_id", "member_id", "read_at"),)
    member_id: Mapped[str] = mapped_column(String(36))
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(String(300))
    ref_id: Mapped[str] = mapped_column(String(36), default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SalaryStructure(Tenanted, Base):
    """A person's monthly base salary from a date. History is kept: a change adds a row. The salary in force on the last day of a month is the one used for
    that whole month."""

    __tablename__ = "salary_structures"
    __table_args__ = (UniqueConstraint("tenant_id", "member_id", "effective_from", name="uq_salary_effective"),)
    member_id: Mapped[str] = mapped_column(String(36))
    effective_from: Mapped[date] = mapped_column(Date)
    monthly_base: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    note: Mapped[str] = mapped_column(String(300), default="")
    set_by: Mapped[str] = mapped_column(String(200), default="")


class PayrollRun(Tenanted, Base):
    """One month's payroll for a company. A draft can be recalculated; a final run is frozen (it can be reopened, which is recorded)."""

    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("tenant_id", "month", name="uq_payroll_month"),)
    month: Mapped[str] = mapped_column(String(7))  # 2026-11
    status: Mapped[str] = mapped_column(String(10), default="draft")
    month_working_days: Mapped[int] = mapped_column(default=0)
    company_name: Mapped[str] = mapped_column(String(120), default="")
    calculated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finalised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finalised_by: Mapped[str] = mapped_column(String(200), default="")


class PayrollLine(Tenanted, Base):
    """One person's pay for one run: the figures it was worked out from, and the result."""

    __tablename__ = "payroll_lines"
    __table_args__ = (UniqueConstraint("run_id", "member_id", name="uq_payroll_line"),)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("payroll_runs.id", ondelete="CASCADE"))
    member_id: Mapped[str] = mapped_column(String(36))
    name: Mapped[str] = mapped_column(String(200), default="")
    employee_code: Mapped[str] = mapped_column(String(30), default="")
    designation: Mapped[str] = mapped_column(String(120), default="")
    monthly_base: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    employed_working_days: Mapped[float] = mapped_column(Float)
    present: Mapped[float] = mapped_column(Float, default=0)
    half_day: Mapped[float] = mapped_column(Float, default=0)
    absent: Mapped[float] = mapped_column(Float, default=0)
    unmarked: Mapped[float] = mapped_column(Float, default=0)
    leave_paid: Mapped[float] = mapped_column(Float, default=0)
    leave_unpaid: Mapped[float] = mapped_column(Float, default=0)
    unpaid_days: Mapped[float] = mapped_column(Float, default=0)
    earned: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    loss_of_pay: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    net_pay: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class PushDevice(Tenanted, Base):
    """A phone that signed in to the mobile app and agreed to notices. The token is an Expo push token; a token belongs to one person at a time."""

    __tablename__ = "push_devices"
    __table_args__ = (UniqueConstraint("token", name="uq_push_token"), Index("ix_push_member", "tenant_id", "member_id"))
    member_id: Mapped[str] = mapped_column(String(36))
    token: Mapped[str] = mapped_column(String(200))
    platform: Mapped[str] = mapped_column(String(10), default="")
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# A company's look and feel: the table, validation and API come from the organization kit (aadi_org.uiconfig), the same in every product.
TenantUiConfig = build_ui_model(Base)