# AI GF — Desktop Companion

PySide6 desktop app with a FastAPI backend powered by Google Gemini (free tier).

## Architecture

```
Desktop App (PySide6)
        │
        ▼
FastAPI Backend
        │
 ├── Memory Manager
 ├── Personality Engine
 ├── Emotion Engine
 ├── Relationship Engine
 ├── RAG (ChromaDB + embeddings)
 ├── SQLite / PostgreSQL
 └── Google Gemini API
```

## Setup

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set your Gemini API key from [aistudio.google.com](https://aistudio.google.com).

## Run

**Option 1 — All-in-one (starts backend + desktop):**
```bash
python run_app.py
```

**Option 2 — Separate terminals:**

Terminal 1:
```bash
python run_backend.py
```

Terminal 2:
```bash
python desktop/main.py
```

## PostgreSQL

Set in `.env`:
```
DATABASE_URL=postgresql://user:password@localhost:5432/ai_gf
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| GET | `/conversations` | List conversations |
| POST | `/conversations` | Create conversation |
| GET | `/conversations/{id}/messages` | Get messages |
| POST | `/conversations/{id}/chat` | Send message |
| GET | `/conversations/{id}/relationship` | Relationship stats |
