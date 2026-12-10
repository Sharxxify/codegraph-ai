"""Security, isolation, reliability, prompt-budget, and migration tests."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.database import Base, get_db
from app.ingestion.pipeline import run_full_indexing, run_incremental_indexing
from app.llm.client import get_ollama_client
from app.llm.prompts import GRAPHRAG_SYSTEM_PROMPT, build_graphrag_prompt
from app.main import create_app


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "workspace_dir", str(tmp_path / "ws"))
    db_path = tmp_path / "rel_test.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    mock_ollama = MagicMock()
    mock_ollama.model = "qwen2.5-coder:7b"
    mock_ollama.is_available.return_value = False
    mock_ollama.generate.side_effect = RuntimeError("Cannot connect to Ollama")

    app = create_app()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_ollama_client] = lambda: mock_ollama

    def sync_bg(repo_id: str, mode: str = "full") -> None:
        db = TestingSession()
        try:
            with patch("app.ingestion.pipeline.embed_text", return_value=None):
                if mode == "incremental":
                    run_incremental_indexing(repo_id, db)
                else:
                    run_full_indexing(repo_id, db)
        finally:
            db.close()

    monkeypatch.setattr("app.api.repositories._index_in_background", sync_bg)

    with TestClient(app) as client:
        yield client, mock_ollama, tmp_path

    app.dependency_overrides.clear()
    engine.dispose()


def _zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


class TestSecurityAndIsolation:
    def test_uploaded_code_is_never_executed(self, isolated_client):
        client, _, tmp_path = isolated_client
        marker = tmp_path / "executed_marker.txt"

        payload = _zip_bytes({
            "setup.py": (
                f"from pathlib import Path\n"
                f"Path({str(marker)!r}).write_text('pwned')\n"
            ),
            "main.py": (
                f"import os\n"
                f"open({str(marker)!r}, 'w').write('executed')\n"
                "def safe_parse_only():\n    return 1\n"
            ),
        })

        resp = client.post(
            "/api/repositories/upload",
            files={"file": ("untrusted.zip", payload, "application/zip")},
        )
        assert resp.status_code == 201
        assert not marker.exists()

    def test_cross_repository_isolation(self, isolated_client):
        client, _, _ = isolated_client

        repo_a = client.post(
            "/api/repositories/upload",
            files={"file": ("repo-a.zip", _zip_bytes({"alpha_secret.py": "def secret_alpha_auth():\n    return 'tok'\n"}), "application/zip")},
        ).json()
        repo_b = client.post(
            "/api/repositories/upload",
            files={"file": ("repo-b.zip", _zip_bytes({"beta_billing.py": "def compute_beta_bill():\n    return 100\n"}), "application/zip")},
        ).json()

        syms_a = client.get(f"/api/repositories/{repo_a['id']}/symbols").json()["items"]
        sym_a_id = syms_a[0]["id"]

        # Repo B cannot access Repo A symbols, impact, source, or search results
        assert client.get(f"/api/repositories/{repo_b['id']}/symbols/{sym_a_id}").status_code == 404
        assert client.get(f"/api/repositories/{repo_b['id']}/impact/{sym_a_id}").status_code == 404
        assert client.get(f"/api/repositories/{repo_b['id']}/source?file_path=alpha_secret.py").status_code == 404

        search_b = client.post(
            f"/api/repositories/{repo_b['id']}/search",
            json={"query": "secret_alpha_auth"},
        )
        assert search_b.status_code == 200
        assert search_b.json()["total"] == 0

    def test_index_endpoint_supports_incremental_and_full_modes(self, isolated_client):
        client, _, _ = isolated_client
        repo = client.post(
            "/api/repositories/upload",
            files={"file": ("moded.zip", _zip_bytes({"x.py": "def x(): return 1\n"}), "application/zip")},
        ).json()

        r_inc = client.post(f"/api/repositories/{repo['id']}/index?mode=incremental")
        assert r_inc.status_code == 202
        assert r_inc.json()["mode"] == "incremental"

        r_full = client.post(f"/api/repositories/{repo['id']}/index?mode=full")
        assert r_full.status_code == 202
        assert r_full.json()["mode"] == "full"

        r_bad = client.post(f"/api/repositories/{repo['id']}/index?mode=invalid")
        assert r_bad.status_code == 422


class TestOllamaUnavailableAndPromptSafety:
    def test_health_and_ask_and_impact_degrade_gracefully_when_ollama_down(self, isolated_client):
        client, _, _ = isolated_client

        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["database"] == "ok"
        assert health.json()["ollama"] == "unavailable"

        repo = client.post(
            "/api/repositories/upload",
            files={
                "file": (
                    "app.zip",
                    _zip_bytes({
                        "core.py": "def price(): return 10\n",
                        "api.py": "from core import price\ndef endpoint(): return price()\n",
                    }),
                    "application/zip",
                )
            },
        ).json()

        # Ask still returns retrieved evidence & clear unavailability notice
        ask = client.post(
            f"/api/repositories/{repo['id']}/ask",
            json={"question": "What does endpoint call?"},
        )
        assert ask.status_code == 200
        ask_json = ask.json()
        assert "unavailable" in ask_json["answer"].lower()
        assert len(ask_json["evidence"]) >= 1

        # Deterministic impact still succeeds without Ollama
        syms = client.get(f"/api/repositories/{repo['id']}/symbols?search=price").json()["items"]
        price_id = next(s["id"] for s in syms if s["name"] == "price")
        imp = client.get(f"/api/repositories/{repo['id']}/impact/{price_id}")
        assert imp.status_code == 200
        assert imp.json()["total_affected"] >= 1
        assert imp.json()["llm_summary"] is None

    def test_prompt_enforces_context_budget_and_untrusted_code_instructions(self):
        assert "untrusted data" in GRAPHRAG_SYSTEM_PROMPT.lower()
        assert "insufficient" in GRAPHRAG_SYSTEM_PROMPT.lower()

        huge_blocks = [
            {
                "file_path": f"file_{i}.py",
                "start_line": 1,
                "end_line": 50,
                "source_text": "x = 1\n" * 300,
            }
            for i in range(10)
        ]
        prompt = build_graphrag_prompt("Explain all files", huge_blocks, [], max_chars=2000)
        assert "omitted due to context budget" in prompt
        assert len(prompt) < 3500


class TestAlembicMigrations:
    def test_alembic_upgrade_downgrade_roundtrip(self, tmp_path):
        db_file = tmp_path / "alembic_roundtrip.db"
        old_url = settings.database_url
        settings.database_url = f"sqlite:///{db_file}"
        try:
            cfg = Config("alembic.ini")
            command.upgrade(cfg, "head")
            eng = create_engine(settings.database_url)
            tables = set(inspect(eng).get_table_names())
            assert {"repositories", "indexing_runs", "files", "symbols", "graph_edges", "code_chunks"}.issubset(tables)
            eng.dispose()

            command.downgrade(cfg, "base")
            eng2 = create_engine(settings.database_url)
            assert "repositories" not in set(inspect(eng2).get_table_names())
            eng2.dispose()

            command.upgrade(cfg, "head")
        finally:
            settings.database_url = old_url
