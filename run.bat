@echo off
rem Starts Employee Management for development: the API on http://127.0.0.1:8101 and the web app on http://localhost:5175 (run setup.bat once first).
cd /d "%~dp0"
docker compose up -d postgres >nul 2>nul
set DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:15443/employees_aadi_test
set AUTH_MODE=dev
set APP_ENV=development
set DEV_TENANT_ID=5ca1ab1e-aad1-4e57-8000-000000000001
start "Employees API" /d "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --port 8101 --reload"
cd frontend
call npm run dev
