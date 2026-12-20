#!/usr/bin/env bash
# One-command start for the Destila Plan Readiness app.
set -e
cd "$(dirname "$0")"

echo "== Installing backend deps =="
pip install -q -r backend/requirements.txt

if [ ! -d frontend/dist ]; then
  echo "== Building frontend =="
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi

echo "== Starting app on http://localhost:8000 =="
python -m uvicorn backend.app.main:app --port 8000