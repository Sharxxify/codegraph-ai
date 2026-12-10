"""Unit tests for semantic chunking and hybrid code search."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.database import Base
from app.ingestion.parsers.base_parser import ParsedSymbol
from app.models import CodeChunk, File, Repository, Symbol
from app.retrieval.chunker import chunk_symbols
from app.retrieval.embedder import encode_embedding
from app.retrieval.search import hybrid_search, lexical_search, semantic_search


@pytest.fixture()
def search_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'search.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()

    repo1 = Repository(id="repo-1", name="repo1", source_type="zip", status="completed")
    repo2 = Repository(id="repo-2", name="repo2", source_type="zip", status="completed")
    db.add_all([repo1, repo2])

    f1 = File(id="file-1", repository_id="repo-1", file_path="auth.py", language="python", size_bytes=100, line_count=10)
    f2 = File(id="file-2", repository_id="repo-1", file_path="billing.ts", language="typescript", size_bytes=100, line_count=10)
    f3 = File(id="file-3", repository_id="repo-2", file_path="secret.py", language="python", size_bytes=100, line_count=10)
    db.add_all([f1, f2, f3])

    s1 = Symbol(
        id="sym-1", repository_id="repo-1", file_id="file-1", symbol_key="k1",
        name="verify_jwt_token", qualified_name="verify_jwt_token", symbol_type="function",
        file_path="auth.py", start_line=1, end_line=6, language="python",
    )
    s2 = Symbol(
        id="sym-2", repository_id="repo-1", file_id="file-2", symbol_key="k2",
        name="calculateInvoice", qualified_name="calculateInvoice", symbol_type="function",
        file_path="billing.ts", start_line=1, end_line=5, language="typescript",
    )
    s3 = Symbol(
        id="sym-3", repository_id="repo-2", file_id="file-3", symbol_key="k3",
        name="verify_jwt_token", qualified_name="verify_jwt_token", symbol_type="function",
        file_path="secret.py", start_line=1, end_line=5, language="python",
    )
    db.add_all([s1, s2, s3])

    c1 = CodeChunk(
        id="c1", repository_id="repo-1", file_id="file-1", symbol_id="sym-1",
        file_path="auth.py", start_line=1, end_line=6, language="python", content_hash="h1",
        source_text="# function: verify_jwt_token\ndef verify_jwt_token(token): return True",
        embedding_model=settings.embedding_model,
        embedding_dim=3,
        embedding=encode_embedding([1.0, 0.0, 0.0]),
    )
    c2 = CodeChunk(
        id="c2", repository_id="repo-1", file_id="file-2", symbol_id="sym-2",
        file_path="billing.ts", start_line=1, end_line=5, language="typescript", content_hash="h2",
        source_text="# function: calculateInvoice\nfunction calculateInvoice() { return 42; }",
        embedding_model=settings.embedding_model,
        embedding_dim=3,
        embedding=encode_embedding([0.0, 1.0, 0.0]),
    )
    # Chunk from a different repository (must never leak into repo-1 results!)
    c3 = CodeChunk(
        id="c3", repository_id="repo-2", file_id="file-3", symbol_id="sym-3",
        file_path="secret.py", start_line=1, end_line=5, language="python", content_hash="h3",
        source_text="# function: verify_jwt_token\ndef verify_jwt_token(): return 'LEAK'",
        embedding_model=settings.embedding_model,
        embedding_dim=3,
        embedding=encode_embedding([1.0, 0.0, 0.0]),
    )
    # Chunk stored with incompatible model/dimension
    c4 = CodeChunk(
        id="c4", repository_id="repo-1", file_id="file-1", symbol_id="sym-1",
        file_path="auth.py", start_line=8, end_line=10, language="python", content_hash="h4",
        source_text="def stale(): pass",
        embedding_model="old-other-model",
        embedding_dim=2,
        embedding=encode_embedding([1.0, 1.0]),
    )
    db.add_all([c1, c2, c3, c4])
    db.commit()

    yield db
    db.close()
    engine.dispose()


class TestChunker:
    def test_chunk_symbols_preserves_boundaries_and_hashes(self):
        sym = ParsedSymbol(
            file_path="auth.py",
            name="login",
            qualified_name="Auth.login",
            symbol_type="method",
            start_line=10,
            end_line=20,
            source_snippet="def login(self): pass",
            docstring="Authenticate user.",
            language="python",
        )
        chunks = chunk_symbols([sym])
        assert len(chunks) == 1
        assert chunks[0].start_line == 10
        assert chunks[0].end_line == 20
        assert "Auth.login" in chunks[0].source_text
        assert len(chunks[0].content_hash) == 64


class TestSearch:
    def test_lexical_search_finds_exact_symbol_and_isolates_repo(self, search_db):
        results = lexical_search("verify_jwt_token", "repo-1", search_db, top_k=5)
        assert len(results) == 1
        assert results[0].file_path == "auth.py"
        assert all(r.file_path != "secret.py" for r in results)

    def test_semantic_search_with_mock_embedding_and_language_filter(self, search_db):
        with patch("app.retrieval.search.embed_text", return_value=[0.0, 1.0, 0.0]):
            results = semantic_search("invoice calculation", "repo-1", search_db, top_k=5, language="typescript")
        assert len(results) == 1
        assert results[0].file_path == "billing.ts"
        assert results[0].score > 0.9

    def test_semantic_search_ignores_incompatible_model_chunks(self, search_db):
        with patch("app.retrieval.search.embed_text", return_value=[1.0, 0.0, 0.0]):
            results = semantic_search("authentication", "repo-1", search_db, top_k=5)
        chunk_ids = [r.chunk_id for r in results]
        assert "c1" in chunk_ids
        assert "c4" not in chunk_ids
        assert "c3" not in chunk_ids

    def test_hybrid_search_falls_back_when_embeddings_unavailable(self, search_db):
        with patch("app.retrieval.search.embed_text", return_value=None):
            results = hybrid_search("verify_jwt_token", "repo-1", search_db, top_k=5)
        assert len(results) >= 1
        assert results[0].file_path == "auth.py"
