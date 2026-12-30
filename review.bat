@echo off
rem Local review of a release: the API on 8101, then the web app signed in as the administrator (http://localhost:5176) and as an ordinary employee (http://localhost:5177).
rem Run setup.bat once first. Data: the Aadi-Test company (python -m app.seed_aadi_test --reset in backend\ puts it back).
cd /d "%~dp0"
docker compose up -d postgres >nul 2>nul
set DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:15443/employees_aadi_test
set AUTH_MODE=dev
set APP_ENV=development
set DEV_TENANT_ID=5ca1ab1e-aad1-4e57-8000-000000000001
start "Employees API" /d "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --port 8101 --reload"
cd frontend
start "Web as administrator" cmd /k "set DEV_AS=prajakta&& set DEV_PORT=5176&& npx vite --config vite.devas.config.ts"
start "Web as employee" cmd /k "set DEV_AS=namrata&& set DEV_PORT=5177&& npx vite --config vite.devas.config.ts"
