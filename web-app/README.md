# TRIDENT Command Centre (Web App)

**Think. Act. Protect.**

Web dashboard and shared HTTP/WebSocket transport for **TRIDENT**, a secure autonomous browser agent system for consumer grievance resolution (warranty claims).

## Project Layout

- `src/app/` — Next.js App Router pages (`/`, `/tasks`, `/tasks/[id]`)
- `src/components/` — UI components (`AppShell`, `GrievanceForm`, `BrowserView`, `MilestoneList`, `ActionLog`, `SecurityAlerts`, `ApprovalDialog`, `ControlBar`, `ResultCard`, `TaskHistoryTable`, etc.)
- `src/hooks/useTaskEvents.ts` — Task snapshot loader, WebSocket live event stream, and reducer state
- `src/lib/` — Shared contracts (`types.ts`), typed HTTP client (`api.ts`), WebSocket client (`ws.ts`), redaction helper (`redact.ts`), and theme tokens (`theme.ts`)
- `mock-api/` — Local FastAPI + SQLite + WebSocket mock backend (`main.py`, `models.py`, `db.py`, `scenario.py`)

## Prerequisites

- Node.js 20+ (tested on Node 24)
- Python 3.10+ (tested on Python 3.14)

## 1. Run the Mock API (Backend)

```bash
cd mock-api
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Optional scenario modes via `MOCK_SCENARIO`:
- `normal` (default): full workflow pausing for approval (`WR-2026-10482`)
- `failure`: portal failure ending in `FAILED`
- `killmid`: slower step delays to demonstrate `Kill` mid-execution

## 2. Run the Frontend (Next.js)

Copy `.env.example` to `.env` (or `.env.local`) if you want to customize endpoints:

```bash
cp .env.example .env
```

Install dependencies and start the development server:

```bash
npm install
npm run dev
```

Open `http://localhost:3000`.

## Running Tests

Frontend unit tests (redaction & event reducer):

```bash
npm test
```

Mock API tests (`pytest`):

```bash
cd mock-api
.venv\Scripts\pytest tests -v
```
