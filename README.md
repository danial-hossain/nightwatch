# Night Watch

Real-time fraud rule engine for Byte City Bank — Byte City AI Hackathon, Mission 01 (RUET CSE Fest 2K27).

**Live:** https://nightwatch-oldw.onrender.com  (`GET /health`, `POST /decide`)

## How it works
- `app/main.py` – FastAPI endpoints
- `app/validation.py` – request validation (400 / 409 errors)
- `app/session.py` – per-night state, seq ordering, duplicates, 1500 ms gap timeout, background rule compilation
- `app/ledger.py` – decision pipeline: money in, frozen, funds, rules, hold capacity, freeze, balance
- `app/compiler.py` – English rule text → JSON rules via Gemini (keyword table + desk conventions, validation, retry, cache)
- `app/engine.py` – rule evaluation (strict types, priority, stop)
- `app/facts.py` – built-in facts and history features

## Run locally
    pip install -r requirements.txt
    # .env: GEMINI_API_KEY=...  GEMINI_MODEL=gemini-3.5-flash-lite
    python -m uvicorn app.main:app --port 8000 --workers 1
    python tools/replay.py http://localhost:8000 docs/Night_Watch_Night_0.json

Tests: `python -m pytest tests -q`

## Team
- Danial Hossain – server, validation, session, ledger, deploy
- Tuli – rule compiler, engine, facts
