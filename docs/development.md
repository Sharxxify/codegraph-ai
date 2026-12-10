# Development Guide

## Local Development Setup

1. **Backend virtual environment (recommended)**:
   ```bash
   cd backend
   python -m venv .venv
   # Windows PowerShell: .venv\Scripts\Activate.ps1
   # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Environment file**:
   - Root `.env` is read automatically by `app.core.config.Settings` whether running from repo root or `backend/`.
   - Keep `.env` untracked (ignored in `.gitignore`) and document any new keys in `.env.example`.

3. **Database & Alembic Migrations**:
   - Apply migrations:
     ```bash
     cd backend
     alembic upgrade head
     ```
   - Create a new migration after editing `app/models/__init__.py`:
     ```bash
     cd backend
     alembic revision --autogenerate -m "describe change"
     ```
   - Note: FastAPI startup also runs `Base.metadata.create_all` as an idempotent safeguard for local SQLite development.

4. **Running Servers**:
   - Backend: `cd backend && python -m uvicorn app.main:app --reload --port 8000`
   - Frontend: `cd frontend && npm run dev` (proxies/connects to `VITE_API_BASE_URL`, defaulting to `http://localhost:8000`)

---

## Indexing Modes

`POST /api/repositories/{repo_id}/index` accepts a `mode` query parameter:
- `mode=incremental` (default): Compares workspace files against DB `File.content_hash` values, reparses only added/modified/renamed files, preserves unchanged symbol/chunk IDs and cached embeddings, and rebuilds `GraphEdge` rows cleanly.
- `mode=full`: Clears and rebuilds all `File`, `Symbol`, `GraphEdge`, and `CodeChunk` records while still reusing cached embeddings matching unchanged `content_hash` values.

---

## Running Tests

```bash
cd backend
python -m pytest -v
```
Tests isolate database state in temporary SQLite files via `tmp_path` and mock external Ollama HTTP calls so the test suite passes offline without requiring a running model.

---

## Running Retrieval Evaluation

Ensure Ollama is running (`ollama serve`) if you want live answer-generation metrics, then run:
```bash
cd backend
python ../scripts/evaluate_retrieval.py
```
If `EMBEDDING_MODEL` (`nomic-embed-text` by default) is not pulled in Ollama, strict vector-only retrieval is reported as inactive (`active: false`) rather than substituting lexical results.
