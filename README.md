# CodeGraph AI

**AI-Powered Codebase Intelligence, GraphRAG, and Change Impact Analysis**

CodeGraph AI indexes software repositories through static Tree-sitter AST parsing, constructs a persistent code knowledge graph, combines semantic/lexical retrieval with graph traversal (GraphRAG), computes deterministic reverse-dependency change impact, and answers codebase questions using a local Ollama LLM (`qwen2.5-coder:7b` by default) with verified source citations.

---

## Core Capabilities

- **Safe Repository Ingestion**: Accepts public Git URLs and `.zip` archives. Validates URLs against SSRF/`file://` schemes, strips credentials, enforces archive path-traversal and size limits, respects `.gitignore`, skips binaries/build directories, and never executes repository code or scripts.
- **Static Code Parsing (Tree-sitter)**: Parses Python, TypeScript, and JavaScript files to extract modules, classes, functions, methods, imports, exports, inheritance, call sites, test symbols, and 1-based line ranges.
- **Code Knowledge Graph**: Builds a NetworkX directed graph backed by relational persistence (`CONTAINS`, `IMPORTS`, `EXPORTS`, `INHERITS`, `CALLS`, `TESTS`) with conservative call resolution to avoid false edges across identically named symbols.
- **Incremental Indexing**: Detects added, modified, deleted, and renamed files via SHA-256 content hashes, preserves unchanged symbol/chunk rows and cached embeddings, and keeps `IndexingRun` history.
- **Hybrid Search & Local GraphRAG**: Combines vector similarity (when an embedding model is available) and lexical TF search, expands callers/callees/imports/tests around matched symbols, enforces prompt character budgets, and generates cited answers via local Ollama.
- **Deterministic Change Impact & Architecture Insights**: Reverse-BFS impact analysis for symbols or files (direct vs. transitive dependents, related tests, dependency paths, cycles) plus circular module import detection and coupling metrics.
- **React + React Flow UI**: Interactive dependency graph with node/edge filters and neighborhood expansion, AI assistant with clickable citations, source inspector drawer, impact analyzer, and architecture insights dashboard.

---

## Architecture & Project Structure

```text
codegraph-ai/
├── backend/
│   ├── alembic/              # Database migrations
│   ├── app/
│   │   ├── api/              # FastAPI REST endpoints
│   │   ├── core/             # Config (.env) and security validators
│   │   ├── db/               # SQLAlchemy engine & sessions
│   │   ├── graph/            # NetworkX graph builder & traversal queries
│   │   ├── impact/           # Deterministic reverse-BFS impact engine
│   │   ├── ingestion/        # Git cloner, ZIP extractor, filter, Tree-sitter parsers, pipeline
│   │   ├── llm/              # Ollama client, GraphRAG orchestrator, prompts
│   │   ├── models/           # SQLAlchemy ORM models
│   │   ├── retrieval/        # Symbol chunker, embedder, hybrid search
│   │   └── schemas/          # Pydantic request/response schemas
│   └── tests/                # pytest unit, security, reliability, and API tests
├── frontend/
│   └── src/
│       ├── components/       # LayoutShell, SourceInspectorDrawer, badges, error boundary
│       ├── features/graph/   # Custom React Flow node card & layout algorithm
│       ├── hooks/            # Health & repository polling hooks
│       ├── pages/            # Dashboard, Repositories, Graph, Assistant, Impact, Insights
│       ├── services/         # Typed FastAPI client
│       └── types/            # TypeScript API interfaces
├── docs/                     # Architecture, API reference, dev guide, evaluation results
├── scripts/                  # Retrieval evaluation & pgvector init SQL
├── docker-compose.yml        # PostgreSQL 16 + pgvector container config
└── .env.example              # Environment variable template
```

See [docs/architecture.md](docs/architecture.md), [docs/api.md](docs/api.md), [docs/development.md](docs/development.md), and [docs/evaluation.md](docs/evaluation.md).

---

## Quick Start

### Prerequisites
- Python 3.11+
- Node.js 20+ and npm
- Git
- **Your own AI model** (choose either option below — no keys are bundled in this repo):
  - **Option A — Local Ollama (Default, free, 100% offline)**:
    ```bash
    ollama pull qwen2.5-coder:7b
    # Optional for semantic vector embeddings (lexical search is used automatically if absent):
    ollama pull nomic-embed-text
    ```
    You can swap `OLLAMA_MODEL` in `.env` to any Ollama model you prefer (e.g., `qwen2.5-coder:3b`, `deepseek-coder-v2`, `llama3.1:8b`).
  - **Option B — Bring Your Own API Key / OpenAI-Compatible Server (Groq, OpenRouter, Gemini, OpenAI, LM Studio, vLLM)**:
    Set these variables in your local `.env` (never commit `.env` or API keys to Git):
    ```env
    LLM_PROVIDER=openai_compatible
    LLM_BASE_URL=https://api.groq.com/openai/v1   # or OpenRouter / Gemini / OpenAI / http://localhost:1234/v1
    LLM_MODEL=llama-3.3-70b-versatile
    LLM_API_KEY=paste-your-own-key-here           # leave blank for local LM Studio / vLLM
    ```

### 1. Configure Environment
```bash
cp .env.example .env
```
By default `.env.example` uses local SQLite (`DATABASE_URL=sqlite:///./codegraph.db`) so no Docker or external database setup is required.

To use PostgreSQL + pgvector via Docker Compose instead:
```bash
docker compose up -d postgres
# Then set DATABASE_URL=postgresql+psycopg2://codegraph:changeme@localhost:5432/codegraph in .env
```

### 2. Start Backend
```bash
cd backend
pip install -r requirements.txt
alembic upgrade head
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
API docs are available at `http://localhost:8000/docs`.

### 3. Start Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Running Tests & Evaluation

```bash
# Backend unit, security, migration, and API tests (uses mocked Ollama; no running LLM needed)
cd backend
python -m pytest -v

# Frontend TypeScript check & Vite build
cd frontend
npm run build

# Retrieval & GraphRAG benchmark (compares vector-only, hybrid, and GraphRAG)
cd backend
python ../scripts/evaluate_retrieval.py
```

---

## Known Limitations & Safe Deployment Notes

- **Single-user local tool**: Authentication, authorization, and multi-tenant isolation are not implemented; deploy only in trusted local or single-user environments.
- **Static analysis scope**: Tree-sitter extracts statically visible imports, classes, functions, methods, inheritance, and call expressions for Python and TypeScript/JavaScript. Dynamic dispatch, reflection (`getattr`), dependency injection containers, and runtime-generated code are not resolved.
- **Storage backend**: SQLite + in-process NumPy cosine similarity is configured by default for zero-dependency local runs; `docker-compose.yml` + Alembic support PostgreSQL + `pgvector`.
- **Embeddings fallback**: If the configured embedding model (`EMBEDDING_MODEL=nomic-embed-text`) is not pulled in Ollama, ingestion skips embedding generation cleanly and search falls back to lexical TF matching.
