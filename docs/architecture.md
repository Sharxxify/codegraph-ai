# CodeGraph AI — Architecture Document

## Overview

CodeGraph AI is an AI-powered developer tool that indexes source code repositories, builds a code knowledge graph, enables semantic search, and answers natural-language questions about codebases using a local LLM (Ollama). All analysis is grounded in real parsed code—no hallucinated relationships.

---

## Environment (Detected)

| Component | Version / Status |
|-----------|-----------------|
| Python | 3.11.9 |
| Node.js | 25.9.0 |
| npm | 11.6.1 |
| Git | 2.42.0 |
| Ollama | Running at http://localhost:11434 |
| LLM Model | qwen2.5-coder:7b (4.4 GB, Q4_K_M) |
| Docker | Not available — see deviation below |

### Deviation: Default Storage Backend

The target architecture supports PostgreSQL + pgvector via `docker-compose.yml` and Alembic migrations (`backend/alembic/`). Because Docker is not installed on the current development machine, `.env` defaults to SQLite via SQLAlchemy (`DATABASE_URL=sqlite:///./codegraph.db`) and in-process NumPy cosine similarity for vector search.

Switching to PostgreSQL only requires starting `docker compose up -d postgres`, updating `DATABASE_URL` in `.env`, and running `alembic upgrade head`.

---

## Module Responsibilities

### backend/app/core/
- config.py — Pydantic Settings loaded from .env
- security.py — Input validation helpers (URL, path traversal)

### backend/app/ingestion/
- pipeline.py — Full and SHA-256 incremental indexing orchestrator (supports added, modified, deleted, and renamed files)
- git_cloner.py — Safe Git clone and shallow pull (`shell=False`, hooks disabled, URL validation, no persisted credentials)
- zip_extractor.py — Safe ZIP extraction (path traversal prevention)
- parsers/ — Tree-sitter Python and TypeScript/JavaScript extraction (modules, classes, functions, methods, calls, imports, exports, inheritance)

### backend/app/graph/
- builder.py — Constructs NetworkX graph and persists CONTAINS, IMPORTS, EXPORTS, INHERITS, CALLS, and TESTS edges conservatively
- queries.py — Graph traversal: callers, callees, imports, module cycles, clusters, shortest paths

### frontend/src/
- React + TypeScript + Vite + Tailwind CSS + React Flow (`@xyflow/react`) UI covering Repository Dashboard, Ingestion, Interactive Code Graph, AI Assistant with verified citations, Change Impact Analysis, and Architecture Insights

---

## Known Limitations (MVP)

1. SQLite default on hosts without Docker: Single-process local DB unless PostgreSQL + pgvector (`docker-compose.yml`) is enabled
2. In-process embeddings: NumPy cosine similarity without an ANN index; falls back to lexical TF search if the configured embedding model (`nomic-embed-text`) is not pulled
3. Static analysis only: Dynamic dispatch, reflection (`getattr`), and runtime-generated behavior are not detected
4. No authentication: Single-user local developer tool
5. Python + TypeScript/JavaScript only in MVP
