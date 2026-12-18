"""Phones registered for push notices."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from aadi_org import tenancy
from app import db as database
from app.auth import CurrentUser, current_user
from app.models import PushDevice, utcnow

router = APIRouter(tags=["devices"])
TOKEN = re.compile(r"^(Exponent|Expo)PushToken\[[A-Za-z0-9_\-]{10,120}\]$")


class DeviceIn(BaseModel):
    token: str
    platform: str = ""


@router.post("/devices", status_code=204)
def register(b: DeviceIn, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    if not TOKEN.match(b.token):
        raise HTTPException(422, "This is not a valid push token.")
    # A token is unique across the product. A phone now used by someone in another company must leave that company first: the one deliberate cross-company step here.
    with database.session() as other, tenancy.unscoped(other):
        other.execute(delete(PushDevice).where(PushDevice.token == b.token, PushDevice.tenant_id != user.tenant_id))
        other.commit()
    d = db.scalar(select(PushDevice).where(PushDevice.token == b.token))
    if d is None:
        d = PushDevice(token=b.token)
        db.add(d)
    d.tenant_id, d.member_id, d.platform, d.last_seen_at = user.tenant_id, user.member_id, b.platform[:10], utcnow()  # a phone that changes hands follows its new owner
    db.commit()
    return Response(status_code=204)


@router.delete("/devices", status_code=204)
def unregister(token: str, user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    db.execute(delete(PushDevice).where(PushDevice.token == token, PushDevice.tenant_id == user.tenant_id, PushDevice.member_id == user.member_id))
    db.commit()
    return Response(status_code=204)
