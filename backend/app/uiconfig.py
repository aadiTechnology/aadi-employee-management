"""A company's look and feel (Aadi UI libraries). The table, validation (generated from the UI library's schema) and the GET/PUT/DELETE /ui-config routes come from
the organization kit and the platform kit; this file only connects them to Employee Management's sign-in, roles and activity log. Presentation only: what a
person may DO is decided by roles and capabilities, never by this configuration."""
from __future__ import annotations

from aadi_org.service import OrgService
from aadi_org.uiconfig import UI_CAPABILITY, create_ui_config_router

from app import db as database
from app.auth import current_user, require_cap
from app.models import TenantUiConfig
from app.org import CATALOG, M


def _audit(db, user, action: str, detail: dict) -> None:
    OrgService(db, M, CATALOG).audit(user.tenant_id, user.email or user.user_id, action, "ui_config", user.tenant_id, **detail)


router = create_ui_config_router(get_db=database.get_db, user=current_user, manager=require_cap(UI_CAPABILITY.key), Model=TenantUiConfig, audit=_audit)
