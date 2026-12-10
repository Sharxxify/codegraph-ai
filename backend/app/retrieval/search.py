"""Hybrid code search: semantic (vector) + lexical (substring/keyword) matching."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional

import numpy as np
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import CodeChunk, Symbol
from app.retrieval.embedder import cosine_similarity, decode_embedding, embed_text

logger = logging.getLogger(__name__)


@dataclass
class SearchResult:
    """A single search result with metadata."""
    chunk_id: str
    symbol_id: Optional[str]
    file_path: str
    start_line: int
    end_line: int
    source_text: str
    language: str
    score: float
    match_type: str  # "semantic" | "lexical" | "hybrid"
    symbol_qualified_name: Optional[str] = None


def semantic_search(
    query: str,
    repo_id: str,
    db: Session,
    top_k: int = 10,
    language: Optional[str] = None,
) -> list[SearchResult]:
    """
    Semantic search over code chunks using cosine similarity.

    Falls back to lexical search if embedding generation fails.
    """
    query_embedding = embed_text(query)
    if query_embedding is None:
        logger.warning("Embedding unavailable, falling back to lexical search")
        return lexical_search(query, repo_id, db, top_k=top_k, language=language)

    query_vec = np.array(query_embedding, dtype=np.float32)

    # Load all chunks for this repo that match the configured embedding model
    chunks_q = db.query(CodeChunk).filter(
        CodeChunk.repository_id == repo_id,
        CodeChunk.embedding.isnot(None),
        CodeChunk.embedding_model == settings.embedding_model,
    )
    if language:
        chunks_q = chunks_q.filter(CodeChunk.language == language)

    chunks = chunks_q.all()
    if not chunks:
        logger.info("No compatible embedded chunks found for repo %s (model=%s)", repo_id, settings.embedding_model)
        return lexical_search(query, repo_id, db, top_k=top_k, language=language)

    # Score all chunks
    scored: list[tuple[float, CodeChunk]] = []
    for chunk in chunks:
        try:
            chunk_vec = decode_embedding(chunk.embedding)
            if len(chunk_vec) != len(query_vec):
                logger.debug("Skipping chunk %s due to dimension mismatch (%d != %d)", chunk.id, len(chunk_vec), len(query_vec))
                continue  # Dimension mismatch (model change)
            sim = cosine_similarity(query_vec, chunk_vec)
            scored.append((sim, chunk))
        except Exception:
            continue

    if not scored:
        return lexical_search(query, repo_id, db, top_k=top_k, language=language)

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:top_k]

    return [
        SearchResult(
            chunk_id=chunk.id,
            symbol_id=chunk.symbol_id,
            file_path=chunk.file_path,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            source_text=chunk.source_text,
            language=chunk.language,
            score=score,
            match_type="semantic",
        )
        for score, chunk in top
    ]


def lexical_search(
    query: str,
    repo_id: str,
    db: Session,
    top_k: int = 10,
    language: Optional[str] = None,
) -> list[SearchResult]:
    """
    Lexical search: match query tokens against chunk source text and symbol names.

    Uses term frequency (TF) scoring as a simple BM25 proxy.
    """
    tokens = _tokenize(query)
    if not tokens:
        return []

    chunks_q = db.query(CodeChunk).filter(CodeChunk.repository_id == repo_id)
    if language:
        chunks_q = chunks_q.filter(CodeChunk.language == language)
    chunks = chunks_q.all()

    scored: list[tuple[float, CodeChunk]] = []
    for chunk in chunks:
        score = _tf_score(tokens, chunk.source_text)
        if score > 0:
            scored.append((score, chunk))

    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:top_k]

    return [
        SearchResult(
            chunk_id=chunk.id,
            symbol_id=chunk.symbol_id,
            file_path=chunk.file_path,
            start_line=chunk.start_line,
            end_line=chunk.end_line,
            source_text=chunk.source_text,
            language=chunk.language,
            score=score,
            match_type="lexical",
        )
        for score, chunk in top
    ]


def hybrid_search(
    query: str,
    repo_id: str,
    db: Session,
    top_k: int = 10,
    language: Optional[str] = None,
    alpha: float = 0.7,
) -> list[SearchResult]:
    """
    Hybrid search combining semantic and lexical scores.

    alpha: weight for semantic score (1-alpha for lexical).
    """
    semantic = semantic_search(query, repo_id, db, top_k=top_k * 2, language=language)
    lexical = lexical_search(query, repo_id, db, top_k=top_k * 2, language=language)

    # Merge by chunk_id
    combined: dict[str, SearchResult] = {}
    for r in semantic:
        combined[r.chunk_id] = SearchResult(
            **{**r.__dict__, "score": r.score * alpha, "match_type": "hybrid"}
        )
    for r in lexical:
        if r.chunk_id in combined:
            combined[r.chunk_id].score += r.score * (1 - alpha)
        else:
            combined[r.chunk_id] = SearchResult(
                **{**r.__dict__, "score": r.score * (1 - alpha), "match_type": "hybrid"}
            )

    results = sorted(combined.values(), key=lambda x: x.score, reverse=True)
    return results[:top_k]


def symbol_name_search(
    query: str,
    repo_id: str,
    db: Session,
    top_k: int = 20,
) -> list[Symbol]:
    """Search symbols by name (exact and substring match)."""
    # Exact match first
    exact = (
        db.query(Symbol)
        .filter(Symbol.repository_id == repo_id, Symbol.name == query)
        .all()
    )
    if exact:
        return exact[:top_k]

    # Substring match
    pattern = f"%{query}%"
    return (
        db.query(Symbol)
        .filter(Symbol.repository_id == repo_id, Symbol.name.like(pattern))
        .limit(top_k)
        .all()
    )


def _tokenize(text: str) -> list[str]:
    """Simple tokenizer: lowercase, split on non-alphanumeric."""
    tokens = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]*", text.lower())
    return [t for t in tokens if len(t) > 2]


def _tf_score(tokens: list[str], text: str) -> float:
    """Simple TF score: count of query token occurrences in text."""
    text_lower = text.lower()
    score = 0.0
    for token in tokens:
        score += text_lower.count(token)
    return score / (len(text) + 1)  # normalize by text length
