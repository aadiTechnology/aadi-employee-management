"""A company's look and feel (Aadi UI libraries): validation against the shared schema, and the API the web and mobile apps read.

The rules live in ui_schema.json, a pinned copy of @aadi/theme-engine's schema.json, so the server and the apps accept exactly the same settings. Presentation only:
what a person may DO is decided by roles and capabilities, never by this configuration. A company's configuration is the "tenant" layer; the apps merge it with
the platform and user layers themselves."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from aadi_org.service import OrgService
from app import db as database
from app.auth import CurrentUser, current_user, require_cap
from app.models import TenantUiConfig, utcnow
from app.org import CATALOG, M

SCHEMA = json.loads(Path(__file__).with_name("ui_schema.json").read_text(encoding="utf-8"))
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
MAX_BYTES = 4000


def _ok(rule: dict, v) -> bool:
    t = rule["type"]
    if t == "enum":
        return v in rule["values"] and not isinstance(v, bool)
    if t == "int":
        return isinstance(v, int) and not isinstance(v, bool) and rule.get("min", v) <= v <= rule.get("max", v)
    if t == "text":
        return isinstance(v, str) and 0 < len(v) <= rule["max"]
    if t == "color":
        return isinstance(v, str) and bool(_COLOR.match(v))
    if t == "font":
        return isinstance(v, str) and v in SCHEMA["approvedFonts"]
    if t == "https_url":
        if not isinstance(v, str) or not v or len(v) > rule["max"] or re.search(r"\s", v):
            return False
        try:
            u = urlsplit(v)
        except ValueError:
            return False
        return u.scheme == "https" and bool(u.hostname) and u.username is None and u.password is None
    return False  # an unknown rule type accepts nothing


def _flatten(obj, prefix=""):
    if not isinstance(obj, dict):
        return [(prefix, obj)]
    out = []
    for k, v in obj.items():
        out.extend(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
    return out


def validate(layer: str, config) -> list[dict]:
    """Everything wrong with one layer's configuration; empty when valid. Unknown keys, values outside the allowed set and keys the layer may not set are problems."""
    if config is None:
        return []
    if not isinstance(config, dict):
        return [{"path": "", "message": "A configuration must be an object."}]
    problems = []
    for path, value in _flatten(config):
        entry = SCHEMA["settings"].get(path)
        if entry is None:
            problems.append({"path": path, "message": "Unknown setting."})
        elif layer not in entry["layers"]:
            problems.append({"path": path, "message": f"The {layer} layer may not set this."})
        elif not _ok(entry["rule"], value):
            problems.append({"path": path, "message": "Value not allowed."})
    return problems


router = APIRouter(tags=["ui-config"])


def _audit(db: Session, user: CurrentUser, action: str, **detail) -> None:
    OrgService(db, M, CATALOG).audit(user.tenant_id, user.email or user.user_id, action, "ui_config", user.tenant_id, **detail)


@router.get("/ui-config")
def get_ui_config(user: CurrentUser = Depends(current_user), db: Session = Depends(database.get_db)):
    """The signed-in person's company configuration (the tenant layer). Public look-and-feel settings only: safe to send to any signed-in person."""
    row = db.scalar(select(TenantUiConfig).where(TenantUiConfig.tenant_id == user.tenant_id))
    return {"config": row.config if row else {}, "schema_version": SCHEMA["schemaVersion"], "can_edit": user.can("settings.manage")}


@router.put("/ui-config")
async def put_ui_config(request: Request, user: CurrentUser = Depends(require_cap("settings.manage")), db: Session = Depends(database.get_db)):
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "That configuration is too large.")
    try:
        body = json.loads(raw or b"null")
    except ValueError:
        raise HTTPException(400, "The request is not valid JSON.") from None
    config = body.get("config") if isinstance(body, dict) else None
    if not isinstance(config, dict):
        raise HTTPException(422, "Send {\"config\": {...}}.")
    problems = validate("tenant", config)
    if problems:
        raise HTTPException(422, "These settings are not allowed: " + "; ".join(f"{p['path'] or 'configuration'} ({p['message']})" for p in problems[:5]))
    row = db.scalar(select(TenantUiConfig).where(TenantUiConfig.tenant_id == user.tenant_id))
    if row is None:
        row = TenantUiConfig(tenant_id=user.tenant_id, config=config)
        db.add(row)
    row.config, row.updated_by, row.updated_at = config, user.email or user.user_id, utcnow()
    _audit(db, user, "ui_config.updated", settings=sorted(p for p, _ in _flatten(config)))
    db.commit()
    return {"config": row.config, "schema_version": SCHEMA["schemaVersion"], "can_edit": True}


@router.delete("/ui-config", status_code=204)
def reset_ui_config(user: CurrentUser = Depends(require_cap("settings.manage")), db: Session = Depends(database.get_db)):
    row = db.scalar(select(TenantUiConfig).where(TenantUiConfig.tenant_id == user.tenant_id))
    if row is not None:
        db.delete(row)
        _audit(db, user, "ui_config.reset")
        db.commit()
