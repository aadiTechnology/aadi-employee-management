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


def ensure_runtime_role() -> None:
    """Create the runtime role if it is missing, keep its password equal to the one in DATABASE_URL, and grant it row access only.
    db/init.sh does this when the database volume is first made; doing it on every start also covers a volume that was made without it
    and a changed secret. Needs the migrator role to be allowed to manage roles (the Postgres superuser in our compose)."""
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
        who, pw, me, db = (sql.Identifier(runtime.username), sql.Literal(runtime.password), sql.Identifier(owner.username),
                           sql.Identifier(owner.database))
        exists = conn.exec_driver_sql("SELECT 1 FROM pg_roles WHERE rolname = %s", (runtime.username,)).first()
        steps = [
            sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}" if exists else "CREATE ROLE {} LOGIN PASSWORD {}").format(who, pw),
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, who),
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(who),
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(who),
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(who),
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}").format(me, who),
            sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {}").format(me, who),
        ]
        for step in steps:
            conn.exec_driver_sql(step.as_string(raw).replace("%", "%%"))
    engine.dispose()


if __name__ == "__main__":
    upgrade()
    try:
        ensure_runtime_role()
    except Exception as exc:  # noqa: BLE001 - do not stop the API from starting
        print(f"Could not set up the runtime database role: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
    import os

    # Staging only: load the fictional Aadi-Test company (safe to repeat). Never on the production address.
    if os.environ.get("STAGING_SEED") == "true" and os.environ.get("APP_BASE_URL", "").rstrip("/") != "https://employees.aaditechnology.com":
        try:
            from app import db as database
            from app import seed_aadi_test as seed
            from app.config import load_settings

            database.init_db(load_settings().database_url)
            for fn in (seed.seed, seed.seed_calendar, seed.seed_leave, seed.seed_salaries):
                fn()
            print("Staging: Aadi-Test company is ready.")
        except Exception as exc:  # noqa: BLE001 - staging data must never stop the API from starting
            print(f"Staging seed failed: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}")
