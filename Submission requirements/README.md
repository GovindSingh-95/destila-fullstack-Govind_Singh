# Destila Full Stack Take-home — Plan Readiness Score

Answers two questions every morning:
1. How much of this month's plan can we actually build on time? (one honest number per month / day / order / product)
2. What one thing should we chase first to raise it? (ranked chase list with an owner)

## One-command start (no Docker required)

From this `app/` folder:

```bash
# Linux/Mac
./start.sh

# Windows (PowerShell)
.\start.bat
```

This installs the Python backend deps, builds the frontend if needed, and starts
`uvicorn backend.app.main:app` on http://localhost:8000. SQLite is used by default
(`destila.db` created on first run) — no Docker/Postgres needed. Set
`DATABASE_URL` to use Postgres instead.

Open http://localhost:8000 — month view, chase list, what-if and the Value Chain
Inbox frame are served by the same FastAPI app.

## API
- `GET /health` — DB seeded, tables loaded
- `POST /seed` — (re)load CSV extracts into the DB
- `POST /score`  body `{as_of_date, plan_version, period_month}` — readiness score + builds + chase list
- `GET /score?as_of_date=...&plan_version=...&period_month=...`
- `GET /chase-list?...` — ranked chase actions
- `GET /builds/{plan_line_id}?as_of_date=...` — parts, bottleneck, readiness
- `POST /what-if` body `{..., extra_stock: {"RM-...": 1200}}` — score delta

## Project layout
```
app/
  backend/app/   FastAPI app: main.py, database.py, etl.py, score.py, schemas.py, routers/
  backend/tests/ pytest tests on the score maths
  frontend/src/  React + TS frontend (built to frontend/dist, served by FastAPI)
  00_SUBMISSION.txt / 01_PARAMETERS.md / 02_DATA_NOTES.md / 03_BACKTEST.md / 04_AI_USAGE.md
  05_ai_transcripts/  (place raw AI chat exports here)
  06_video.mp4 / 07_screenshots/ / 08_code.zip  (for the submission folder)
```
The factory CSV data lives in the workspace `data/` folder (gitignored — do not publish).

## Back-test (1 Nov 2026)
- Predicted readiness: 9.89% (using only data known by 1 Nov)
- Actually built in November: 45.96% (10,020 / 21,800 units, matched by order + product + month)
- Gap: 36.07 points; the score is too low. One screw part (RM-SCR-0408) with no POs limits the whole month.
- Details and what I verified: `03_BACKTEST.md`

## Known limitations
- Value Chain Inbox: [placeholder only / finished: edit this].
- Stock is pooled across orders (snapshot `so_id` reservations are not applied).
- Parts with no POs but a moving stock level are treated as fixed stock.