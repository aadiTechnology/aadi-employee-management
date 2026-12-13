"""The company holiday list."""

from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db as database
from app.auth import CurrentUser, require_cap
from app.models import Holiday
from app.org import CATALOG, M
from app.workcalendar import get_settings, today_in
from aadi_org.service import OrgService

router = APIRouter(tags=["holidays"])


class HolidayIn(BaseModel):
    date: dt.date
    name: str = Field(max_length=120)


class HolidayPatch(BaseModel):
    model_config = {"extra": "forbid"}
    date: dt.date | None = None
    name: str | None = Field(None, max_length=120)


def _out(h: Holiday) -> dict:
    return {"id": h.id, "date": h.holiday_date.isoformat(), "name": h.name, "weekday": h.holiday_date.strftime("%A")}


def _audit(db: Session, user: CurrentUser, action: str, h: Holiday) -> None:
    OrgService(db, M, CATALOG).audit(user.tenant_id, user.email or user.user_id, action, "holiday", h.id, date=h.holiday_date.isoformat(), name=h.name)


def _get(db: Session, tenant: str, hid: str) -> Holiday:
    h = db.scalar(select(Holiday).where(Holiday.tenant_id == tenant, Holiday.id == hid))
    if h is None:
        raise HTTPException(404, "Holiday not found.")
    return h


def _clean(name: str) -> str:
    name = name.strip()
    if not name:
        raise HTTPException(422, "Enter a name for the holiday.")
    return name


@router.get("/holidays")
def list_holidays(year: int = 0, user: CurrentUser = Depends(require_cap("holidays.view")), db: Session = Depends(database.get_db)):
    year = year or today_in(get_settings(db, user.tenant_id)[1]).year
    if not 2000 <= year <= 2100:
        raise HTTPException(422, "Year must be between 2000 and 2100.")
    rows = db.scalars(select(Holiday).where(Holiday.tenant_id == user.tenant_id, Holiday.holiday_date >= dt.date(year, 1, 1),
                                           Holiday.holiday_date <= dt.date(year, 12, 31)).order_by(Holiday.holiday_date)).all()
    return {"year": year, "holidays": [_out(h) for h in rows]}


@router.post("/holidays", status_code=201)
def add_holiday(b: HolidayIn, user: CurrentUser = Depends(require_cap("holidays.manage")), db: Session = Depends(database.get_db)):
    if db.scalar(select(Holiday.id).where(Holiday.tenant_id == user.tenant_id, Holiday.holiday_date == b.date)):
        raise HTTPException(409, "There is already a holiday on this date.")
    h = Holiday(tenant_id=user.tenant_id, holiday_date=b.date, name=_clean(b.name))
    db.add(h)
    db.flush()
    _audit(db, user, "holiday.created", h)
    db.commit()
    return _out(h)


@router.patch("/holidays/{hid}")
def update_holiday(hid: str, b: HolidayPatch, user: CurrentUser = Depends(require_cap("holidays.manage")), db: Session = Depends(database.get_db)):
    h = _get(db, user.tenant_id, hid)
    if b.date is not None and b.date != h.holiday_date:
        if db.scalar(select(Holiday.id).where(Holiday.tenant_id == user.tenant_id, Holiday.holiday_date == b.date)):
            raise HTTPException(409, "There is already a holiday on this date.")
        h.holiday_date = b.date
    if b.name is not None:
        h.name = _clean(b.name)
    _audit(db, user, "holiday.updated", h)
    db.commit()
    return _out(h)


@router.delete("/holidays/{hid}", status_code=204)
def delete_holiday(hid: str, user: CurrentUser = Depends(require_cap("holidays.manage")), db: Session = Depends(database.get_db)):
    h = _get(db, user.tenant_id, hid)
    _audit(db, user, "holiday.deleted", h)
    db.delete(h)
    db.commit()
    return Response(status_code=204)
