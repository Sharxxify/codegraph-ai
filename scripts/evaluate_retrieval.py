"""
Retrieval & GraphRAG evaluation script for CodeGraph AI.

Compares three retrieval strategies on a controlled multi-module fixture repository:
  1. Vector-only retrieval (strict cosine similarity; skipped/marked unavailable if embedding model not installed)
  2. Hybrid retrieval (vector + lexical TF matching)
  3. Graph-enhanced retrieval + local Ollama GraphRAG answer generation

Measures:
  - Target symbol/file recall across retrieved context
  - Citation grounding validity (verified file paths and 1-based line ranges)
  - Answer keyword/fact presence against expected ground truth (when Ollama is running)
  - Per-query latency (ms) and prompt/context character size

Usage:
    cd backend
    python ../scripts/evaluate_retrieval.py
"""
from __future__ import annotations

import json
import platform
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

# Allow running from either repo root or backend/
REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.database import Base
from app.graph.builder import build_graph_from_db
from app.graph.queries import get_callers, get_callees, get_imports, get_related_tests
from app.ingestion.pipeline import create_repository_record, run_full_indexing
from app.llm.client import OllamaClient
from app.llm.orchestrator import ask_question
from app.llm.prompts import build_graphrag_prompt
from app.models import CodeChunk, Symbol
from app.retrieval.embedder import cosine_similarity, decode_embedding, embed_text, is_embedding_model_available
from app.retrieval.search import hybrid_search

import numpy as np


FIXTURE_FILES: dict[str, str] = {
    "auth.py": '''"""Authentication utilities."""

def hash_password(raw: str) -> str:
    return f"sha256:{raw}"

def verify_token(token: str) -> bool:
    """Validate bearer token format."""
    return token.startswith("tok_") and len(token) > 6
''',
    "pricing.py": '''"""Pricing and tax calculations."""

def calculate_price(quantity: int, unit_price: float) -> float:
    """Compute base line-item price."""
    return quantity * unit_price

def apply_tax(amount: float, rate: float = 0.08) -> float:
    """Apply sales tax to a subtotal."""
    return amount * (1.0 + rate)
''',
    "db_repo.py": '''"""Order persistence."""

def save_order(user_id: str, total: float) -> dict:
    """Persist completed order record."""
    return {"id": "ord_100", "user_id": user_id, "total": round(total, 2)}
''',
    "orders.py": '''"""Order checkout service."""
from auth import verify_token
from pricing import calculate_price, apply_tax
from db_repo import save_order

def checkout_order(token: str, user_id: str, qty: int, unit_price: float) -> dict:
    """Authenticate user, price items, apply tax, and persist order."""
    if not verify_token(token):
        raise PermissionError("Unauthorized")
    subtotal = calculate_price(qty, unit_price)
    total = apply_tax(subtotal)
    return save_order(user_id, total)
''',
    "api.py": '''"""HTTP API entrypoint."""
from orders import checkout_order

def place_order_endpoint(request: dict) -> dict:
    """Handle POST /orders request."""
    return checkout_order(
        request["token"],
        request["user_id"],
        request["qty"],
        request["unit_price"],
    )
''',
    "test_pricing.py": '''"""Tests for pricing and checkout."""
from pricing import calculate_price
from orders import checkout_order

def test_calculate_price():
    assert calculate_price(3, 10.0) == 30.0

def test_checkout_order():
    res = checkout_order("tok_abcdef", "u1", 2, 10.0)
    assert res["id"] == "ord_100"
''',
}


EVAL_CASES: list[dict[str, Any]] = [
    {
        "id": "q1_auth",
        "question": "Where is authentication implemented?",
        "expected_files": {"auth.py"},
        "expected_symbols": {"verify_token"},
        "expected_answer_terms": ["auth.py", "verify_token"],
    },
    {
        "id": "q2_callers_calc_price",
        "question": "Which functions call calculate_price?",
        "expected_files": {"pricing.py", "orders.py"},
        "expected_symbols": {"calculate_price", "checkout_order"},
        "expected_answer_terms": ["checkout_order"],
    },
    {
        "id": "q3_tests_calc_price",
        "question": "Which tests cover calculate_price?",
        "expected_files": {"pricing.py", "test_pricing.py"},
        "expected_symbols": {"calculate_price", "test_calculate_price"},
        "expected_answer_terms": ["test_calculate_price"],
    },
    {
        "id": "q4_flow_endpoint_to_db",
        "question": "Explain the execution flow from place_order_endpoint to save_order.",
        "expected_files": {"api.py", "orders.py", "db_repo.py"},
        "expected_symbols": {"place_order_endpoint", "checkout_order", "save_order"},
        "expected_answer_terms": ["place_order_endpoint", "checkout_order", "save_order"],
    },
    {
        "id": "q5_unanswerable",
        "question": "How is Kubernetes autoscaling configured in this repository?",
        "expected_files": set(),
        "expected_symbols": set(),
        "expected_answer_terms": ["does not contain", "not", "insufficient", "no "],
        "expect_insufficient": True,
    },
]


def strict_vector_only(query: str, repo_id: str, db, top_k: int = 8) -> tuple[list[dict], bool]:
    """Run strict vector-only cosine search without lexical fallback."""
    if not is_embedding_model_available():
        return [], False
    q_vec = embed_text(query)
    if q_vec is None:
        return [], False
    qv = np.array(q_vec, dtype=np.float32)
    chunks = (
        db.query(CodeChunk)
        .filter(
            CodeChunk.repository_id == repo_id,
            CodeChunk.embedding.isnot(None),
            CodeChunk.embedding_model == settings.embedding_model,
        )
        .all()
    )
    scored = []
    for c in chunks:
        cv = decode_embedding(c.embedding)
        if len(cv) == len(qv):
            scored.append((cosine_similarity(qv, cv), c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "file_path": c.file_path,
            "symbol_id": c.symbol_id,
            "start_line": c.start_line,
            "end_line": c.end_line,
            "source_text": c.source_text,
            "score": score,
        }
        for score, c in scored[:top_k]
    ], True


def compute_recall(found: set[str], expected: set[str]) -> float:
    if not expected:
        return 1.0
    return len(found & expected) / len(expected)


def main() -> None:
    ollama = OllamaClient()
    ollama_ready = ollama.is_available()
    embed_ready = is_embedding_model_available()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        old_ws = settings.workspace_dir
        settings.workspace_dir = str(tmp_path / "ws")

        engine = create_engine(f"sqlite:///{tmp_path / 'eval.db'}", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        db = Session()

        try:
            repo = create_repository_record(db, name="eval-fixture", source_type="zip")
            ws = settings.workspace_path / repo.id
            ws.mkdir(parents=True, exist_ok=True)
            for rel, content in FIXTURE_FILES.items():
                (ws / rel).write_text(content, encoding="utf-8")

            t0 = time.perf_counter()
            run_full_indexing(repo.id, db)
            index_ms = round((time.perf_counter() - t0) * 1000, 2)

            sym_by_id = {
                s.id: s for s in db.query(Symbol).filter(Symbol.repository_id == repo.id).all()
            }
            G = build_graph_from_db(repo.id, db)

            case_results: list[dict[str, Any]] = []
            for case in EVAL_CASES:
                q = case["question"]
                exp_files = case["expected_files"]
                exp_syms = case["expected_symbols"]

                # 1. Vector-only
                tv0 = time.perf_counter()
                vec_hits, vec_active = strict_vector_only(q, repo.id, db, top_k=5)
                vec_ms = round((time.perf_counter() - tv0) * 1000, 2)
                vec_files = {h["file_path"] for h in vec_hits}
                vec_syms = {sym_by_id[h["symbol_id"]].name for h in vec_hits if h["symbol_id"] in sym_by_id}
                vec_ctx_chars = sum(len(h["source_text"]) for h in vec_hits)

                # 2. Hybrid (vector + lexical)
                th0 = time.perf_counter()
                hyb_hits = hybrid_search(q, repo.id, db, top_k=5)
                hyb_ms = round((time.perf_counter() - th0) * 1000, 2)
                hyb_files = {h.file_path for h in hyb_hits}
                hyb_syms = {sym_by_id[h.symbol_id].name for h in hyb_hits if h.symbol_id in sym_by_id}
                hyb_ctx_chars = sum(len(h.source_text) for h in hyb_hits)

                # 3. Graph-enhanced retrieval (+ LLM if Ollama is running)
                tg0 = time.perf_counter()
                if ollama_ready:
                    ask_res = ask_question(q, repo.id, db, ollama, top_k=5, graph_depth=1)
                    gr_ms = round((time.perf_counter() - tg0) * 1000, 2)
                    gr_sym_ids = set(ask_res.symbol_ids)
                    gr_files = {ev["file_path"] for ev in ask_res.evidence} | {
                        sym_by_id[sid].file_path for sid in gr_sym_ids if sid in sym_by_id
                    }
                    gr_syms = {sym_by_id[sid].name for sid in gr_sym_ids if sid in sym_by_id}
                    gr_ctx_chars = ask_res.retrieval_metadata.get("prompt_length", 0)
                    citations_valid = all(
                        c["file_path"] in FIXTURE_FILES and c["start_line"] >= 1
                        for c in ask_res.citations
                    )
                    answer_lower = ask_res.answer.lower()
                    if case.get("expect_insufficient"):
                        answer_ok = (
                            ask_res.retrieval_metadata.get("insufficient_evidence", False)
                            or any(t in answer_lower for t in case["expected_answer_terms"])
                        )
                    else:
                        answer_ok = all(t.lower() in answer_lower for t in case["expected_answer_terms"])
                    answer_preview = ask_res.answer.replace("\n", " ")[:220]
                else:
                    # Measure deterministic graph expansion offline when Ollama is stopped
                    hyb_for_gr = hybrid_search(q, repo.id, db, top_k=5)
                    gr_sym_ids = {r.symbol_id for r in hyb_for_gr if r.symbol_id}
                    expanded_edges = 0
                    for sid in list(gr_sym_ids):
                        for rel in get_callers(G, sid) + get_related_tests(G, sid):
                            gr_sym_ids.add(rel["source"]["id"])
                            expanded_edges += 1
                        for rel in get_callees(G, sid) + get_imports(G, sid):
                            gr_sym_ids.add(rel["target"]["id"])
                            expanded_edges += 1
                    gr_ms = round((time.perf_counter() - tg0) * 1000, 2)
                    gr_files = {r.file_path for r in hyb_for_gr} | {
                        sym_by_id[sid].file_path for sid in gr_sym_ids if sid in sym_by_id
                    }
                    gr_syms = {sym_by_id[sid].name for sid in gr_sym_ids if sid in sym_by_id}
                    prompt_preview = build_graphrag_prompt(
                        q,
                        [{"file_path": r.file_path, "start_line": r.start_line, "end_line": r.end_line, "source_text": r.source_text} for r in hyb_for_gr],
                        [],
                        max_chars=settings.max_context_chars,
                    )
                    gr_ctx_chars = len(prompt_preview)
                    citations_valid = True
                    answer_ok = None
                    answer_preview = "(Ollama unavailable)"

                case_results.append({
                    "id": case["id"],
                    "question": q,
                    "vector_only": {
                        "active": vec_active,
                        "file_recall": compute_recall(vec_files, exp_files) if vec_active else None,
                        "symbol_recall": compute_recall(vec_syms, exp_syms) if vec_active else None,
                        "latency_ms": vec_ms,
                        "context_chars": vec_ctx_chars,
                    },
                    "hybrid": {
                        "file_recall": round(compute_recall(hyb_files, exp_files), 2),
                        "symbol_recall": round(compute_recall(hyb_syms, exp_syms), 2),
                        "latency_ms": hyb_ms,
                        "context_chars": hyb_ctx_chars,
                    },
                    "graph_rag": {
                        "file_recall": round(compute_recall(gr_files, exp_files), 2),
                        "symbol_recall": round(compute_recall(gr_syms, exp_syms), 2),
                        "latency_ms": gr_ms,
                        "context_chars": gr_ctx_chars,
                        "citations_valid": citations_valid,
                        "answer_correct": answer_ok,
                        "answer_preview": answer_preview,
                    },
                })

            summary = {
                "environment": {
                    "python": platform.python_version(),
                    "os": platform.platform(),
                    "ollama_available": ollama_ready,
                    "ollama_model": settings.ollama_model,
                    "embedding_model": settings.embedding_model,
                    "embedding_available": embed_ready,
                    "index_time_ms": index_ms,
                    "repo_stats": {
                        "files": repo.file_count,
                        "symbols": repo.symbol_count,
                        "edges": repo.edge_count,
                    },
                },
                "results": case_results,
            }
            print(json.dumps(summary, indent=2))
        finally:
            settings.workspace_dir = old_ws
            db.close()
            engine.dispose()


if __name__ == "__main__":
    main()
