"""A person's own in-app notices."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import db as database
from app.auth import CurrentUser, current_user
from app.models import Notification, utcnow

router = APIRouter(tags=["notifications"])


def _mine(user: CurrentUser):
    return (Notification.tenant_id == user.tenant_id, Notification.member_id == user.member_id)


@router.get("/notifications")
def list_notifications(user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    rows = db.scalars(select(Notification).where(*_mine(user)).order_by(Notification.created_at.desc()).limit(30)).all()
    unread = db.scalar(select(func.count()).select_from(Notification).where(*_mine(user), Notification.read_at.is_(None))) or 0
    return {"unread": unread, "items": [{"id": n.id, "kind": n.kind, "message": n.message, "ref_id": n.ref_id, "read": n.read_at is not None,
                                          "created_at": n.created_at.isoformat()} for n in rows]}


@router.post("/notifications/read-all", status_code=204)
def read_all(user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    db.execute(update(Notification).where(*_mine(user), Notification.read_at.is_(None)).values(read_at=utcnow()))
    db.commit()


@router.post("/notifications/{nid}/read", status_code=204)
def read_one(nid: str, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    n = db.scalar(select(Notification).where(*_mine(user), Notification.id == nid))
    if n is None:
        raise HTTPException(404, "Notice not found.")
    if n.read_at is None:
        n.read_at = utcnow()
        db.commit()
