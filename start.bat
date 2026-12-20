@echo off
:: One-command start for the Destila Plan Readiness app.
cd /d "%~dp0"

echo == Installing backend deps ==
pip install -q -r backend\requirements.txt

if not exist frontend\dist\nul (
  echo == Building frontend ==
  cd frontend && npm install --no-audit --no-fund && npm run build
  cd ..
)

echo == Starting app on http://localhost:8000 ==
python -m uvicorn backend.app.main:app --port 8000