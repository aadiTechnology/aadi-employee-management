"""In-app notices. Every notice is created here, so email (a later sprint) and push (Sprint 5) can be sent from the same place."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from aadi_org.caps import Access
from app import push, sharedsvc
from app.models import Notification, PushDevice
from app.org import M


def notify(db: Session, tenant: str, member_id: str, kind: str, message: str, ref_id: str = "") -> None:
    db.add(Notification(tenant_id=tenant, member_id=member_id, kind=kind, message=message[:300], ref_id=ref_id))
    tokens = db.scalars(select(PushDevice.token).where(PushDevice.tenant_id == tenant, PushDevice.member_id == member_id)).all()
    if tokens:
        push.queue(db, list(tokens), message, kind, ref_id)
    _email(db, tenant, member_id, kind, message, ref_id)


EMAIL_SUBJECTS = {"leave.requested": "New leave request", "leave.approved": "Your leave was approved", "leave.rejected": "Your leave was not approved",
                  "leave.cancelled": "A leave request was cancelled", "payslip.ready": "Your payslip is ready",
                  "attendance.correction.requested": "Attendance correction to approve", "attendance.correction.approved": "Your attendance correction was approved",
                  "attendance.correction.rejected": "Your attendance correction was not approved"}


def _email(db: Session, tenant: str, member_id: str, kind: str, message: str, ref_id: str) -> None:
    """Also email the notice through the shared Email service when it is configured. Best effort: never raises, never blocks the change."""
    svc = sharedsvc.current
    if svc is None or not svc.email_enabled or kind not in EMAIL_SUBJECTS:
        return
    try:
        member = db.get(M.Member, member_id)
        if member is None or not member.email:
            return
        svc.send_email(tenant, [member.email], EMAIL_SUBJECTS[kind], f"{message}\n\nOpen Aadi Employee Management to see the details.", f"{kind}:{ref_id}:{member_id}")
    except Exception:  # noqa: BLE001
        logging.getLogger("employees.shared").exception("email notice failed")


def approvers_for(db: Session, tenant: str, requester, cap: str = "leave.approve") -> list[str]:
    """Who should be told about a request (leave by default; cap names another approval capability): the person's manager when the manager may approve; otherwise everyone who may approve for the whole
    company. Never the requester."""
    roles = {r.id: Access(r.caps or []) for r in db.scalars(select(M.Role).where(M.Role.tenant_id == tenant)).all()}
    members = db.scalars(select(M.Member).where(M.Member.tenant_id == tenant, M.Member.status == "active")).all()
    if requester.manager_id:
        boss = next((m for m in members if m.id == requester.manager_id), None)
        if boss is not None and roles.get(boss.role_id, Access([])).scope(cap) in ("all", "team"):
            return [boss.id]
    return [m.id for m in members if m.id != requester.id and roles.get(m.role_id, Access([])).scope(cap) == "all"]
