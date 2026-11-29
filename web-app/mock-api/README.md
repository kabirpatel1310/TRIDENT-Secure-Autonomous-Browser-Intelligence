# TRIDENT Mock API

Local FastAPI + WebSocket mock backend for the TRIDENT Web App Command Centre.

## Setup & Run

```bash
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

## Scenario Modes

Set `MOCK_SCENARIO` before starting `uvicorn`:

- `MOCK_SCENARIO=normal` (default): full warranty claim flow pausing at approval.
- `MOCK_SCENARIO=failure`: support portal failure ending with `FAILED` / `UNCERTAIN`.
- `MOCK_SCENARIO=killmid`: slower step timing so an operator can demo `Kill` mid-run.

## Tests

```bash
pytest
```
