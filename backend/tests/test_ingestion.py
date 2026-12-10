"""Unit and integration tests for repository ingestion, filtering, extraction, and pipeline persistence."""
from __future__ import annotations

import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.database import Base
from app.graph.builder import build_graph_from_db
from app.graph.queries import detect_circular_module_dependencies, get_callers
from app.ingestion.file_filter import detect_languages, iter_source_files
from app.ingestion.git_cloner import clone_repository
from app.ingestion.pipeline import create_repository_record, run_full_indexing, run_incremental_indexing
from app.ingestion.zip_extractor import extract_zip
from app.models import CodeChunk, File, GraphEdge, IndexingRun, Repository, Symbol


@pytest.fixture()
def db_session_factory(tmp_path):
    """Provide an isolated SQLite session factory for ingestion tests."""
    db_path = tmp_path / "test_ingest.db"
    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    yield Session
    engine.dispose()


class TestFileFilter:
    def test_respects_gitignore_and_excludes_dirs(self, tmp_path):
        (tmp_path / ".gitignore").write_text("ignored_dir/\n*.secret.py\n", encoding="utf-8")
        (tmp_path / "app.py").write_text("def main():\n    return 1\n", encoding="utf-8")
        (tmp_path / "config.secret.py").write_text("SECRET = 'x'\n", encoding="utf-8")
        (tmp_path / "ignored_dir").mkdir()
        (tmp_path / "ignored_dir" / "skip.py").write_text("x = 1\n", encoding="utf-8")
        (tmp_path / "node_modules").mkdir()
        (tmp_path / "node_modules" / "pkg.js").write_text("function a() {}\n", encoding="utf-8")
        (tmp_path / "bundle.min.js").write_text("var a=1;", encoding="utf-8")
        (tmp_path / "binary.py").write_bytes(b"def x():\x00\x01\x02")
        (tmp_path / "notes.md").write_text("# readme\n", encoding="utf-8")

        files = list(iter_source_files(tmp_path))
        rels = [f.relative_path for f in files]
        assert rels == ["app.py"]

    def test_detects_python_and_typescript(self, tmp_path):
        (tmp_path / "a.py").write_text("def a(): pass\n", encoding="utf-8")
        (tmp_path / "b.ts").write_text("export function b() { return 1; }\n", encoding="utf-8")
        assert detect_languages(tmp_path) == ["python", "typescript"]


class TestZipExtractor:
    def test_extracts_valid_zip(self, tmp_path):
        zip_path = tmp_path / "repo.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("src/main.py", "def run():\n    return True\n")

        dest = tmp_path / "out"
        extract_zip(zip_path, dest)
        assert (dest / "src" / "main.py").is_file()

    def test_rejects_path_traversal_zip(self, tmp_path):
        zip_path = tmp_path / "evil.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("../../outside.py", "print('evil')\n")

        with pytest.raises(ValueError, match="traversal"):
            extract_zip(zip_path, tmp_path / "out")

    def test_rejects_corrupt_zip(self, tmp_path):
        bad = tmp_path / "corrupt.zip"
        bad.write_bytes(b"not a zip archive")
        with pytest.raises(RuntimeError, match="Invalid or corrupt ZIP"):
            extract_zip(bad, tmp_path / "out")


class TestGitCloner:
    def test_clones_using_subprocess_arg_array_without_shell(self, tmp_path):
        dest = tmp_path / "clone"
        with patch("app.ingestion.git_cloner.subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0, stderr="")
            clone_repository("https://user:token@github.com/org/repo.git", dest)

            mock_run.assert_called_once()
            args, kwargs = mock_run.call_args
            cmd = args[0]
            assert isinstance(cmd, list)
            assert kwargs.get("shell") is False
            # Credentials must be stripped from URL passed to git
            assert "user:token" not in " ".join(cmd)
            assert "https://github.com/org/repo.git" in cmd


class TestFullIngestionPipeline:
    def test_indexes_repo_persists_across_sessions_and_resolves_conservatively(
        self, tmp_path, db_session_factory, monkeypatch
    ):
        # Point workspace_dir to tmp_path
        monkeypatch.setattr(settings, "workspace_dir", str(tmp_path / "workspaces"))

        db1 = db_session_factory()
        repo = create_repository_record(db1, name="shop-demo", source_type="zip")
        repo_ws = settings.workspace_path / repo.id
        repo_ws.mkdir(parents=True, exist_ok=True)

        # Create multi-module Python repo where TWO files define `process()`
        (repo_ws / "pricing.py").write_text(
            "def calculate_price(qty, unit):\n"
            "    return qty * unit\n\n"
            "def process():\n"
            "    return calculate_price(2, 5)\n",
            encoding="utf-8",
        )
        (repo_ws / "unrelated.py").write_text(
            "def process():\n"
            "    return 'unrelated'\n",
            encoding="utf-8",
        )
        (repo_ws / "order.py").write_text(
            "from pricing import calculate_price, process\n\n"
            "def checkout():\n"
            "    return process() + calculate_price(1, 10)\n",
            encoding="utf-8",
        )
        (repo_ws / "test_order.py").write_text(
            "from order import checkout\n\n"
            "def test_checkout_ok():\n"
            "    assert checkout() >= 0\n",
            encoding="utf-8",
        )

        # Mock embedding calls so test stays fast & offline
        with patch("app.ingestion.pipeline.embed_text", return_value=[0.1, 0.2, 0.3, 0.4]):
            run_full_indexing(repo.id, db1)

        repo_id = repo.id
        db1.close()

        # Re-open a brand new DB session (simulating app restart persistence)
        db2 = db_session_factory()
        try:
            persisted = db2.query(Repository).filter(Repository.id == repo_id).first()
            assert persisted is not None
            assert persisted.status == "completed"
            assert persisted.file_count == 4
            assert persisted.symbol_count > 4
            assert persisted.edge_count > 0
            assert "python" in (persisted.languages or "")

            runs = db2.query(IndexingRun).filter(IndexingRun.repository_id == repo_id).all()
            assert len(runs) == 1
            assert runs[0].status == "completed"

            # Verify Graph reconstruction from DB
            G = build_graph_from_db(repo_id, db2)
            pricing_process = (
                db2.query(Symbol)
                .filter(Symbol.repository_id == repo_id, Symbol.file_path == "pricing.py", Symbol.name == "process")
                .first()
            )
            unrelated_process = (
                db2.query(Symbol)
                .filter(Symbol.repository_id == repo_id, Symbol.file_path == "unrelated.py", Symbol.name == "process")
                .first()
            )
            checkout_sym = (
                db2.query(Symbol)
                .filter(Symbol.repository_id == repo_id, Symbol.name == "checkout")
                .first()
            )

            assert pricing_process and unrelated_process and checkout_sym
            # Conservative call resolution: checkout imports process from pricing.py -> links ONLY to pricing.process
            pricing_callers = [c["source"]["id"] for c in get_callers(G, pricing_process.id)]
            unrelated_callers = [c["source"]["id"] for c in get_callers(G, unrelated_process.id)]
            assert checkout_sym.id in pricing_callers
            assert checkout_sym.id not in unrelated_callers

            # Verify CONTAINS and IMPORTS edges exist
            edge_types = {e.relationship_type for e in db2.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).all()}
            assert "CONTAINS" in edge_types
            assert "IMPORTS" in edge_types
            assert "CALLS" in edge_types
            assert "TESTS" in edge_types

            # Verify chunks linked cleanly to distinct symbol IDs
            chunks = db2.query(CodeChunk).filter(CodeChunk.repository_id == repo_id).all()
            assert len(chunks) > 0
            assert all(c.symbol_id is not None for c in chunks)
            assert all(c.embedding is not None for c in chunks)
        finally:
            db2.close()

    def test_detects_circular_module_imports(self, tmp_path, db_session_factory, monkeypatch):
        monkeypatch.setattr(settings, "workspace_dir", str(tmp_path / "workspaces"))
        db = db_session_factory()
        try:
            repo = create_repository_record(db, name="cycle-mod", source_type="zip")
            ws = settings.workspace_path / repo.id
            ws.mkdir(parents=True, exist_ok=True)
            (ws / "a.py").write_text("import b\ndef fa(): return 1\n", encoding="utf-8")
            (ws / "b.py").write_text("import a\ndef fb(): return 2\n", encoding="utf-8")

            with patch("app.ingestion.pipeline.embed_text", return_value=None):
                run_full_indexing(repo.id, db)

            G = build_graph_from_db(repo.id, db)
            mod_cycles = detect_circular_module_dependencies(G)
            assert len(mod_cycles) >= 1
            cycle_files = {node["file_path"] for node in mod_cycles[0]}
            assert cycle_files == {"a.py", "b.py"}
        finally:
            db.close()

    def test_relative_workspace_dir_indexes_symbols(self, tmp_path, db_session_factory, monkeypatch):
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(settings, "workspace_dir", "./rel_workspace")
        db = db_session_factory()
        try:
            repo = create_repository_record(db, name="rel-ws-test", source_type="zip")
            ws = settings.workspace_path / repo.id
            ws.mkdir(parents=True, exist_ok=True)
            (ws / "hello.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")

            with patch("app.ingestion.pipeline.embed_text", return_value=None):
                run_full_indexing(repo.id, db)

            refreshed = db.query(Repository).filter(Repository.id == repo.id).first()
            assert refreshed.status == "completed"
            assert refreshed.symbol_count >= 2  # module + greet
        finally:
            db.close()


class TestIncrementalIndexing:
    def test_noop_incremental_skips_reparsing_and_preserves_history(
        self, tmp_path, db_session_factory, monkeypatch
    ):
        monkeypatch.setattr(settings, "workspace_dir", str(tmp_path / "ws"))
        db = db_session_factory()
        try:
            repo = create_repository_record(db, name="inc-noop", source_type="zip")
            ws = settings.workspace_path / repo.id
            ws.mkdir(parents=True, exist_ok=True)
            (ws / "a.py").write_text("def alpha():\n    return 1\n", encoding="utf-8")
            (ws / "b.py").write_text("from a import alpha\n\ndef beta():\n    return alpha()\n", encoding="utf-8")

            with patch("app.ingestion.pipeline.embed_text", return_value=[0.1, 0.2]) as mock_embed:
                run_full_indexing(repo.id, db)
                initial_calls = mock_embed.call_count
                assert initial_calls > 0

                before_chunk_ids = {
                    c.id for c in db.query(CodeChunk).filter(CodeChunk.repository_id == repo.id).all()
                }
                mock_embed.reset_mock()
                summary = run_incremental_indexing(repo.id, db)
                assert mock_embed.call_count == 0
                assert summary == {"added": 0, "modified": 0, "deleted": 0, "renamed": 0, "unchanged": 2}

                after_chunk_ids = {
                    c.id for c in db.query(CodeChunk).filter(CodeChunk.repository_id == repo.id).all()
                }
                assert before_chunk_ids == after_chunk_ids
                runs = db.query(IndexingRun).filter(IndexingRun.repository_id == repo.id).all()
                assert len(runs) == 2
        finally:
            db.close()

    def test_incremental_handles_add_modify_delete_and_rename(
        self, tmp_path, db_session_factory, monkeypatch
    ):
        monkeypatch.setattr(settings, "workspace_dir", str(tmp_path / "ws"))
        db = db_session_factory()
        try:
            repo = create_repository_record(db, name="inc-changes", source_type="zip")
            ws = settings.workspace_path / repo.id
            ws.mkdir(parents=True, exist_ok=True)
            (ws / "keep.py").write_text(
                "from target import compute_v2\n\ndef runner():\n    return compute_v2()\n",
                encoding="utf-8",
            )
            (ws / "target.py").write_text("def old_fn():\n    return 1\n", encoding="utf-8")
            (ws / "obsolete.py").write_text("def dead_fn():\n    return 0\n", encoding="utf-8")
            (ws / "helper.py").write_text("def shared_helper():\n    return 42\n", encoding="utf-8")

            with patch("app.ingestion.pipeline.embed_text", return_value=[0.2, 0.4, 0.6]):
                run_full_indexing(repo.id, db)

            keep_sym_before = (
                db.query(Symbol)
                .filter(Symbol.repository_id == repo.id, Symbol.file_path == "keep.py", Symbol.name == "runner")
                .first()
            )
            assert keep_sym_before is not None

            # Apply filesystem changes:
            # 1. Modify target.py
            (ws / "target.py").write_text("def compute_v2():\n    return 99\n", encoding="utf-8")
            # 2. Delete obsolete.py
            (ws / "obsolete.py").unlink()
            # 3. Rename helper.py -> utils.py (identical content)
            (ws / "helper.py").rename(ws / "utils.py")
            # 4. Add new_mod.py
            (ws / "new_mod.py").write_text("def brand_new():\n    return 'new'\n", encoding="utf-8")

            embedded_texts: list[str] = []

            def track_embed(text: str):
                embedded_texts.append(text)
                return [0.2, 0.4, 0.6]

            with patch("app.ingestion.pipeline.embed_text", side_effect=track_embed):
                summary = run_incremental_indexing(repo.id, db)

            assert summary == {
                "added": 1,
                "modified": 1,
                "deleted": 1,
                "renamed": 1,
                "unchanged": 1,
            }

            # Unchanged file preserved its exact Symbol ID
            keep_sym_after = (
                db.query(Symbol)
                .filter(Symbol.repository_id == repo.id, Symbol.file_path == "keep.py", Symbol.name == "runner")
                .first()
            )
            assert keep_sym_after is not None
            assert keep_sym_after.id == keep_sym_before.id

            # Deleted/stale symbols removed
            assert (
                db.query(Symbol)
                .filter(Symbol.repository_id == repo.id, Symbol.name == "dead_fn")
                .first()
                is None
            )
            assert (
                db.query(Symbol)
                .filter(Symbol.repository_id == repo.id, Symbol.name == "old_fn")
                .first()
                is None
            )

            # Renamed symbol preserved embedding without re-calling embed_text for shared_helper
            assert not any("shared_helper" in txt for txt in embedded_texts)
            utils_sym = (
                db.query(Symbol)
                .filter(Symbol.repository_id == repo.id, Symbol.file_path == "utils.py", Symbol.name == "shared_helper")
                .first()
            )
            assert utils_sym is not None
            utils_chunk = (
                db.query(CodeChunk)
                .filter(CodeChunk.symbol_id == utils_sym.id)
                .first()
            )
            assert utils_chunk is not None and utils_chunk.embedding is not None

            # Cross-file CALLS edge updated from unchanged keep.runner -> modified target.compute_v2
            G = build_graph_from_db(repo.id, db)
            compute_sym = (
                db.query(Symbol)
                .filter(Symbol.repository_id == repo.id, Symbol.name == "compute_v2")
                .first()
            )
            assert compute_sym is not None
            callers = [c["source"]["id"] for c in get_callers(G, compute_sym.id)]
            assert keep_sym_after.id in callers
        finally:
            db.close()
