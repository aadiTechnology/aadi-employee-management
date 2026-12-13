"""Run migrations: python -m app.migrate  (uses MIGRATION_DATABASE_URL, else DATABASE_URL)."""

from pathlib import Path

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]


def upgrade(url: str | None = None) -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "alembic"))
    if url:
        cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def sync_runtime_password() -> None:
    """The runtime role is created once, when the database volume is first made. Make its password match DATABASE_URL on every start,
    so a changed or mismatched secret cannot lock the API out of its own database."""
    import os

    from psycopg import sql
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from app.config import _normalise_url

    owner_url, app_url = os.environ.get("MIGRATION_DATABASE_URL", ""), os.environ.get("DATABASE_URL", "")
    if not (owner_url and app_url):
        return
    owner, runtime = make_url(_normalise_url(owner_url)), make_url(_normalise_url(app_url))
    if not runtime.username or not runtime.password or runtime.username == owner.username:
        return
    engine = create_engine(owner)
    with engine.begin() as conn:
        raw = conn.connection.driver_connection
        stmt = sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(runtime.username), sql.Literal(runtime.password)).as_string(raw)
        conn.exec_driver_sql(stmt)
    engine.dispose()


if __name__ == "__main__":
    upgrade()
    try:
        sync_runtime_password()
        open("/tmp/sync_status.txt", "w").write("sync ok")
    except Exception as exc:  # noqa: BLE001 - do not stop the API from starting
        print(f"Could not sync the runtime database password: {type(exc).__name__}")
        open("/tmp/sync_status.txt", "w").write(f"sync failed: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
