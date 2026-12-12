#!/bin/sh
# Runs once, when the database volume is first created. Creates the runtime role: it can read and write rows but cannot create or change tables
# (the owner role, POSTGRES_USER, runs the migrations).
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE employees_app LOGIN PASSWORD '$APP_DB_PASSWORD';
GRANT CONNECT ON DATABASE "$POSTGRES_DB" TO employees_app;
GRANT USAGE ON SCHEMA public TO employees_app;
ALTER DEFAULT PRIVILEGES FOR ROLE "$POSTGRES_USER" IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO employees_app;
ALTER DEFAULT PRIVILEGES FOR ROLE "$POSTGRES_USER" IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO employees_app;
SQL
