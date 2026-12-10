"""Unit tests for deterministic change impact analysis."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import Base
from app.impact.analyzer import analyze_file_impact, analyze_impact
from app.models import File, GraphEdge, Repository, Symbol


@pytest.fixture()
def impact_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'impact.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = Session()

    repo = Repository(id="r1", name="impact-repo", source_type="zip", status="completed")
    f_core = File(id="f-core", repository_id="r1", file_path="core.py", language="python", size_bytes=50, line_count=10)
    f_srv = File(id="f-srv", repository_id="r1", file_path="service.py", language="python", size_bytes=50, line_count=10)
    f_api = File(id="f-api", repository_id="r1", file_path="api.py", language="python", size_bytes=50, line_count=10)
    f_tst = File(id="f-tst", repository_id="r1", file_path="test_core.py", language="python", size_bytes=50, line_count=10)
    db.add_all([repo, f_core, f_srv, f_api, f_tst])

    s_core = Symbol(
        id="core_fn", repository_id="r1", file_id="f-core", symbol_key="k_core",
        name="calculate_price", qualified_name="calculate_price", symbol_type="function",
        file_path="core.py", start_line=1, end_line=5, language="python",
    )
    s_srv = Symbol(
        id="srv_fn", repository_id="r1", file_id="f-srv", symbol_key="k_srv",
        name="create_order", qualified_name="create_order", symbol_type="function",
        file_path="service.py", start_line=1, end_line=8, language="python",
    )
    s_api = Symbol(
        id="api_fn", repository_id="r1", file_id="f-api", symbol_key="k_api",
        name="post_order", qualified_name="post_order", symbol_type="function",
        file_path="api.py", start_line=1, end_line=8, language="python",
    )
    s_tst = Symbol(
        id="tst_fn", repository_id="r1", file_id="f-tst", symbol_key="k_tst",
        name="test_price", qualified_name="test_price", symbol_type="function",
        file_path="test_core.py", start_line=1, end_line=5, is_test=True, language="python",
    )
    db.add_all([s_core, s_srv, s_api, s_tst])

    # Edges: post_order -> create_order -> calculate_price ; test_price -> calculate_price
    db.add_all([
        GraphEdge(id="e1", repository_id="r1", source_symbol_id="srv_fn", target_symbol_id="core_fn", relationship_type="CALLS"),
        GraphEdge(id="e2", repository_id="r1", source_symbol_id="api_fn", target_symbol_id="srv_fn", relationship_type="CALLS"),
        GraphEdge(id="e3", repository_id="r1", source_symbol_id="tst_fn", target_symbol_id="core_fn", relationship_type="TESTS"),
        # Also test multi-edge (CALLS + TESTS)
        GraphEdge(id="e4", repository_id="r1", source_symbol_id="tst_fn", target_symbol_id="core_fn", relationship_type="CALLS"),
    ])
    db.commit()

    yield db
    db.close()
    engine.dispose()


class TestImpactAnalyzer:
    def test_direct_and_transitive_dependents(self, impact_db):
        report = analyze_impact("r1", "core_fn", impact_db, max_depth=4)
        direct_ids = {n.symbol_id for n in report.direct_dependents}
        trans_ids = {n.symbol_id for n in report.transitive_dependents}

        assert "srv_fn" in direct_ids
        assert "api_fn" in trans_ids
        assert report.total_affected >= 2
        assert len(report.related_tests) >= 1
        assert len(report.dependency_path_nodes) >= 1

    def test_handles_missing_symbol(self, impact_db):
        report = analyze_impact("r1", "missing-id", impact_db)
        assert report.total_affected == 0
        assert report.direct_dependents == []

    def test_handles_cycles_without_infinite_loop(self, impact_db):
        # Add cycle edge: core_fn -> api_fn
        impact_db.add(
            GraphEdge(id="e_cyc", repository_id="r1", source_symbol_id="core_fn", target_symbol_id="api_fn", relationship_type="CALLS")
        )
        impact_db.commit()

        report = analyze_impact("r1", "core_fn", impact_db, max_depth=5)
        assert report.cycles_detected is True
        assert report.total_affected >= 2

    def test_file_level_impact_analysis(self, impact_db):
        report = analyze_file_impact("r1", "core.py", impact_db, max_depth=4)
        direct_ids = {n.symbol_id for n in report.direct_dependents}
        assert "srv_fn" in direct_ids
