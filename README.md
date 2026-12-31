# ApplyPilot AI

Your personal, self-hosted AI Job Application Copilot (Chrome Manifest V3 Extension + FastAPI Backend).

## Architecture
- **Extension (`extension/`)**: Chrome Manifest V3, React, TypeScript, Tailwind CSS, Side Panel UI, content scripts for job detection & autofill.
- **Backend (`backend/`)**: FastAPI, SQLite, PyMuPDF + python-docx, Multi-provider AI Router (OpenRouter primary: `nvidia/nemotron-3.5-super-vl:free`, fallback: `z-ai/glm-5.3:free`, plus optional Groq fallback).

## Quick Start

### 1. Backend
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # Add your OPENROUTER_API_KEY and optional GROQ_API_KEY
uvicorn app.main:app --reload --port 8000
```

### 2. Extension
```bash
cd extension
npm install
npm run build
```
Then open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**, and select `ApplyPilot-AI/extension/dist`.
