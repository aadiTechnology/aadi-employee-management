"""Mobile push notices through Expo's push service.

A notice is created in app/notify.py; when the database transaction that created it commits, a push goes to each of the person's registered phones.
Sending never blocks or fails the request: it runs in a background thread, errors are logged, and a token Expo reports as no longer registered is deleted.
Expo's push service needs no credential of ours for notices to Expo-built apps; the Android and iOS keys live in the owner's Expo project (see docs/MOBILE.md).
When a shared push service exists (the registry's "push"), swap send_to_expo for a call to it."""

from __future__ import annotations

import logging
import os
import threading

import httpx
from sqlalchemy import delete, event
from sqlalchemy.orm import Session

logger = logging.getLogger("employees.push")

EXPO_URL = "https://exp.host/--/api/v2/push/send"
TITLE = "Employee Management"
send_override = None  # tests replace this: callable(list[dict]) -> list[dict] (Expo-style tickets)
run_in_thread = True  # tests set False so the push has been sent when the request returns


def enabled() -> bool:
    return os.environ.get("PUSH_ENABLED", "1") not in ("0", "false", "no")


def send_to_expo(messages: list[dict]) -> list[dict]:
    resp = httpx.post(EXPO_URL, json=messages, timeout=8, headers={"Accept": "application/json", "Content-Type": "application/json"})
    resp.raise_for_status()
    return resp.json().get("data", [])


def queue(db: Session, tokens: list[str], body: str, kind: str, ref_id: str) -> None:
    """Remember pushes for this transaction; they go out after it commits (and never if it rolls back)."""
    for t in tokens:
        db.info.setdefault("push", []).append({"to": t, "title": TITLE, "body": body[:200], "sound": "default", "data": {"kind": kind, "ref_id": ref_id}})


def _deliver(messages: list[dict]) -> None:
    from aadi_org import tenancy
    from app import db as database
    from app.models import PushDevice
    sender = send_override or send_to_expo
    try:
        dead: list[str] = []
        for i in range(0, len(messages), 100):
            batch = messages[i:i + 100]
            for msg, ticket in zip(batch, sender(batch)):
                if ticket.get("status") == "error" and (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                    dead.append(msg["to"])
        if dead:
            with database.session() as db, tenancy.unscoped(db):  # a dead phone token is removed whichever company registered it
                db.execute(delete(PushDevice).where(PushDevice.token.in_(dead)))
                db.commit()
    except Exception:  # noqa: BLE001 - a push problem must never reach the person who triggered it
        logger.exception("push delivery failed")


@event.listens_for(Session, "after_commit")
def _after_commit(session: Session) -> None:
    messages = session.info.pop("push", None)
    if not messages or not enabled():
        return
    if run_in_thread:
        threading.Thread(target=_deliver, args=(messages,), daemon=True).start()
    else:
        _deliver(messages)


@event.listens_for(Session, "after_rollback")
def _after_rollback(session: Session) -> None:
    session.info.pop("push", None)
