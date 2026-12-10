"""End-to-end FastAPI endpoint tests using TestClient and isolated SQLite DB."""
from __future__ import annotations

import io
import zipfile
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.database import Base, get_db
from app.ingestion.pipeline import run_full_indexing
from app.llm.client import get_ollama_client
from app.main import create_app


@pytest.fixture()
def api_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_dir", str(tmp_path / "workspaces"))
    db_path = tmp_path / "api_test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    mock_ollama = MagicMock()
    mock_ollama.model = "qwen2.5-coder:7b"
    mock_ollama.is_available.return_value = True
    mock_ollama.generate.return_value = "calculate_price is defined in [pricing.py:L1-L2] and called by checkout."

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_ollama_client] = lambda: mock_ollama

    # Patch background task indexing to use our test SessionLocal synchronously
    def sync_test_index(repo_id: str) -> None:
        db = TestingSessionLocal()
        try:
            with patch("app.ingestion.pipeline.embed_text", return_value=[0.5, 0.5, 0.5]):
                run_full_indexing(repo_id, db)
        finally:
            db.close()

    monkeypatch.setattr("app.api.repositories._index_in_background", sync_test_index)

    with TestClient(app) as client:
        yield client, mock_ollama

    app.dependency_overrides.clear()
    engine.dispose()


def _make_sample_zip_bytes() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "pricing.py",
            "def calculate_price(qty, price):\n    return qty * price\n",
        )
        zf.writestr(
            "checkout.py",
            "from pricing import calculate_price\n\n"
            "def place_order():\n    return calculate_price(2, 15)\n",
        )
        zf.writestr(
            "test_checkout.py",
            "from checkout import place_order\n\n"
            "def test_place_order():\n    assert place_order() == 30\n",
        )
    return buf.getvalue()


class TestHealthAndValidation:
    def test_health_endpoint(self, api_client):
        client, _ = api_client
        with patch("app.api.routes.is_embedding_model_available", return_value=False):
            resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["database"] == "ok"
        assert data["ollama"] == "ok"
        assert data["embedding_available"] is False

    def test_rejects_private_git_url_with_400(self, api_client):
        client, _ = api_client
        resp = client.post("/api/repositories", json={"url": "http://127.0.0.1/private.git"})
        assert resp.status_code == 400

    def test_rejects_non_zip_upload(self, api_client):
        client, _ = api_client
        resp = client.post(
            "/api/repositories/upload",
            files={"file": ("code.tar.gz", b"abc", "application/gzip")},
        )
        assert resp.status_code == 400


class TestEndToEndWorkflowAPI:
    def test_upload_index_graph_search_ask_impact_insights_and_delete(self, api_client):
        client, _ = api_client

        # 1. Upload ZIP and trigger indexing
        zip_bytes = _make_sample_zip_bytes()
        upload_resp = client.post(
            "/api/repositories/upload",
            files={"file": ("demo-shop.zip", zip_bytes, "application/zip")},
        )
        assert upload_resp.status_code == 201
        repo_id = upload_resp.json()["id"]

        # 2. Check status
        status_resp = client.get(f"/api/repositories/{repo_id}/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["status"] == "completed"
        assert status_resp.json()["file_count"] == 3

        # 3. List symbols & fetch detail
        sym_resp = client.get(f"/api/repositories/{repo_id}/symbols?search=calculate_price")
        assert sym_resp.status_code == 200
        items = sym_resp.json()["items"]
        assert len(items) == 1
        calc_id = items[0]["id"]

        detail_resp = client.get(f"/api/repositories/{repo_id}/symbols/{calc_id}")
        assert detail_resp.status_code == 200
        assert "def calculate_price" in detail_resp.json()["source_snippet"]
        assert len(detail_resp.json()["callers"]) >= 1

        # 4. Safe source reading + rejection of unindexed path
        files_resp = client.get(f"/api/repositories/{repo_id}/files")
        assert files_resp.status_code == 200
        assert files_resp.json()["total"] == 3

        src_resp = client.get(f"/api/repositories/{repo_id}/source?file_path=pricing.py&start_line=1&end_line=2")
        assert src_resp.status_code == 200
        assert "calculate_price" in src_resp.json()["content"]

        bad_src = client.get(f"/api/repositories/{repo_id}/source?file_path=../../etc/passwd")
        assert bad_src.status_code == 404

        # 5. Graph filtering & neighborhood expansion
        graph_resp = client.get(f"/api/repositories/{repo_id}/graph?center_symbol_id={calc_id}&depth=2")
        assert graph_resp.status_code == 200
        assert len(graph_resp.json()["nodes"]) >= 2

        # 6. Search endpoint
        with patch("app.retrieval.search.embed_text", return_value=[0.5, 0.5, 0.5]):
            search_resp = client.post(
                f"/api/repositories/{repo_id}/search",
                json={"query": "calculate_price", "top_k": 5},
            )
        assert search_resp.status_code == 200
        assert search_resp.json()["total"] >= 1

        # 7. Ask endpoint (GraphRAG)
        with patch("app.retrieval.search.embed_text", return_value=[0.5, 0.5, 0.5]):
            ask_resp = client.post(
                f"/api/repositories/{repo_id}/ask",
                json={"question": "How is calculate_price used?"},
            )
        assert ask_resp.status_code == 200
        ask_data = ask_resp.json()
        assert len(ask_data["evidence"]) >= 1
        assert len(ask_data["citations"]) >= 1
        assert ask_data["citations"][0]["file_path"]

        # 8. Impact endpoints (symbol + file)
        imp_sym = client.get(f"/api/repositories/{repo_id}/impact/{calc_id}")
        assert imp_sym.status_code == 200
        assert imp_sym.json()["total_affected"] >= 1

        imp_file = client.post(
            f"/api/repositories/{repo_id}/impact",
            json={"file_path": "pricing.py", "max_depth": 3},
        )
        assert imp_file.status_code == 200
        assert imp_file.json()["total_affected"] >= 1

        # 9. Insights endpoint
        ins_resp = client.get(f"/api/repositories/{repo_id}/insights")
        assert ins_resp.status_code == 200
        assert "circular_module_dependencies" in ins_resp.json()
        assert "metrics_explanation" in ins_resp.json()

        # 10. Delete repository cleans up
        del_resp = client.delete(f"/api/repositories/{repo_id}")
        assert del_resp.status_code == 204
        assert client.get(f"/api/repositories/{repo_id}").status_code == 404
