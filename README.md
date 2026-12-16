# PULSEBRIDGE

### Integration Reliability & Automation Platform

PulseBridge is a developer-focused SaaS platform designed to
monitor API and webhook integrations, detect failures,
automate recovery, and provide AI-powered incident analysis.

## Core Features

- Real-time API and webhook monitoring
- Automated failure detection
- Intelligent retry mechanisms
- Event tracking and replay
- AI-powered root cause analysis
- Integration testing and analytics

## Technology Stack

- Python
- FastAPI
- React
- PostgreSQL
- Redis
- RabbitMQ
- Docker

## Development Team

- Rudranilkesh
- Debdoot Dutta (@Debdoot20)

## Run Day 1 locally

Use Node 22.12 or later and Python 3.13. Run the following from the repository root in two PowerShell terminals. Docker and application credentials are unnecessary for this local scaffold.

In terminal A, install the backend dependencies and start FastAPI.

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
backend/.venv/Scripts/python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In terminal B, install the locked frontend dependencies and start Vite.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

The local proxy defaults to `http://127.0.0.1:8000`. To override it, copy `frontend/.env.example` to `frontend/.env.local` and set `PULSEBRIDGE_API_TARGET`. The example contains only a local URL. Keep private values in ignored environment files and remember that Vite exposes variables prefixed with `VITE_` to the browser.

Open the [workspace](http://127.0.0.1:5173) and select **Check connection**. The status should show **API connected**. Open **Events** to see the empty state. Stop FastAPI and check again to see **API unavailable**, then restart FastAPI and retry.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/healthz
Invoke-RestMethod http://127.0.0.1:5173/api/healthz
```

Both health checks should return status `ok`. The backend publishes [interactive API docs](http://127.0.0.1:8000/docs). Run `npm.cmd run build` from `frontend` to type-check and build the client.

## Vision

To make software integrations more reliable, observable,
and easier to manage.
