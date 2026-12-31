@echo off
cd /d "c:\Users\bharg\OneDrive\Documents\ztest\ApplyPilot-AI\backend"
echo Starting ApplyPilot AI Backend on http://127.0.0.1:8000 ...
".\.venv\Scripts\uvicorn.exe" app.main:app --host 127.0.0.1 --port 8000
pause
