"""Change impact analysis: deterministic BFS over reverse dependency graph."""
from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

import networkx as nx
from sqlalchemy.orm import Session

from app.graph.builder import build_graph_from_db
from app.graph.queries import _edge_has_type, get_related_tests
from app.models import Symbol

logger = logging.getLogger(__name__)

# Relationship types that constitute a dependency
DEPENDENCY_TYPES = ("CALLS", "IMPORTS", "INHERITS")


@dataclass
class ImpactNode:
    """A symbol affected by a potential change."""
    symbol_id: str
    name: str
    qualified_name: str
    file_path: str
    start_line: int
    end_line: int
    symbol_type: str
    relationship_path: list[str]  # e.g. ["CALLS", "IMPORTS"]
    depth: int
    is_direct: bool
    is_test: bool = False


@dataclass
class ImpactReport:
    """Full impact analysis report."""
    target_symbol_id: str
    target_name: str
    direct_dependents: list[ImpactNode]
    transitive_dependents: list[ImpactNode]
    related_tests: list[dict]
    dependency_paths: list[list[str]]
    total_affected: int
    cycles_detected: bool = False
    dependency_path_nodes: list[list[dict]] = field(default_factory=list)


def _matching_dep_type(edge_data: dict) -> Optional[str]:
    """Return the first dependency relationship type present on an edge, if any."""
    for rel_type in DEPENDENCY_TYPES:
        if _edge_has_type(edge_data, rel_type):
            return rel_type
    return None


def _run_reverse_bfs(
    G: nx.DiGraph,
    seed_ids: list[str],
    exclude_ids: set[str],
    max_depth: int,
) -> tuple[list[ImpactNode], list[ImpactNode], list[dict], list[list[str]], list[list[dict]], bool]:
    """Run deterministic BFS over reverse dependency edges from one or more seed symbol IDs."""
    visited: dict[str, ImpactNode] = {}
    queue: deque[tuple[str, int, list[str], str]] = deque()
    for sid in seed_ids:
        if sid in G:
            queue.append((sid, 0, [], sid))

    origin_for_dep: dict[str, str] = {}

    while queue:
        current_id, depth, path, origin_id = queue.popleft()

        if depth >= max_depth:
            continue

        for predecessor in G.predecessors(current_id):
            edge_data = G.edges[predecessor, current_id]
            rel_type = _matching_dep_type(edge_data)
            if not rel_type:
                continue

            if predecessor in exclude_ids or predecessor in visited:
                continue

            attrs = G.nodes.get(predecessor, {})
            new_path = path + [rel_type]

            node = ImpactNode(
                symbol_id=predecessor,
                name=attrs.get("name", "?"),
                qualified_name=attrs.get("qualified_name") or attrs.get("name", "?"),
                file_path=attrs.get("file_path", "?"),
                start_line=attrs.get("start_line", 1),
                end_line=attrs.get("end_line", 1),
                symbol_type=attrs.get("symbol_type", "?"),
                relationship_path=new_path,
                depth=depth + 1,
                is_direct=(depth == 0),
                is_test=attrs.get("is_test", False),
            )
            visited[predecessor] = node
            origin_for_dep[predecessor] = origin_id

            if depth + 1 < max_depth:
                queue.append((predecessor, depth + 1, new_path, origin_id))

    direct = [n for n in visited.values() if n.is_direct]
    transitive = [n for n in visited.values() if not n.is_direct]
    direct.sort(key=lambda n: n.qualified_name)
    transitive.sort(key=lambda n: (n.depth, n.qualified_name))

    # Collect related tests from all seed nodes (deduplicated)
    related_tests: list[dict] = []
    seen_test_ids: set[str] = set()
    for sid in seed_ids:
        for t in get_related_tests(G, sid):
            tid = t["source"]["id"]
            if tid not in seen_test_ids and tid not in exclude_ids:
                seen_test_ids.add(tid)
                related_tests.append(t)

    # Also include any test symbols found in direct/transitive dependents
    for dep in direct + transitive:
        if dep.is_test and dep.symbol_id not in seen_test_ids:
            seen_test_ids.add(dep.symbol_id)
            related_tests.append({
                "source": {
                    "id": dep.symbol_id,
                    "name": dep.name,
                    "qualified_name": dep.qualified_name,
                    "file_path": dep.file_path,
                    "start_line": dep.start_line,
                    "end_line": dep.end_line,
                    "symbol_type": dep.symbol_type,
                },
                "relationship_type": "TESTS" if "TESTS" in dep.relationship_path else dep.relationship_path[0],
                "is_test": True,
            })

    # Find paths for visualization
    paths: list[list[str]] = []
    path_nodes: list[list[dict]] = []
    rev_G = G.reverse()
    for dep in (direct + transitive)[:10]:
        origin_id = origin_for_dep.get(dep.symbol_id, seed_ids[0])
        try:
            p = nx.shortest_path(rev_G, origin_id, dep.symbol_id)
            paths.append(p)
            path_nodes.append([
                {
                    "id": nid,
                    "name": G.nodes.get(nid, {}).get("name", "?"),
                    "qualified_name": G.nodes.get(nid, {}).get("qualified_name", "?"),
                    "file_path": G.nodes.get(nid, {}).get("file_path", "?"),
                    "symbol_type": G.nodes.get(nid, {}).get("symbol_type", "?"),
                }
                for nid in p
            ])
        except Exception:
            pass

    cycles_detected = False
    try:
        sub = G.subgraph(list(visited.keys()) + list(seed_ids))
        cycles = list(nx.simple_cycles(sub))
        cycles_detected = len([c for c in cycles if len(c) > 1]) > 0
    except Exception:
        pass

    return direct, transitive, related_tests, paths, path_nodes, cycles_detected


def analyze_impact(
    repo_id: str,
    symbol_id: str,
    db: Session,
    max_depth: int = 4,
) -> ImpactReport:
    """
    Analyze the potential impact of changing a symbol.

    Uses BFS over the reverse dependency graph (predecessors = dependents).
    Traverses CALLS, IMPORTS, and INHERITS relationships in reverse.
    Returns a deterministic ImpactReport. LLM summarization is done separately.
    """
    G = build_graph_from_db(repo_id, db)

    if symbol_id not in G:
        return ImpactReport(
            target_symbol_id=symbol_id,
            target_name="<unknown>",
            direct_dependents=[],
            transitive_dependents=[],
            related_tests=[],
            dependency_paths=[],
            total_affected=0,
        )

    target_attrs = G.nodes[symbol_id]
    target_name = target_attrs.get("qualified_name") or target_attrs.get("name", "?")
    direct, transitive, related_tests, paths, path_nodes, cycles_detected = _run_reverse_bfs(
        G, seed_ids=[symbol_id], exclude_ids={symbol_id}, max_depth=max_depth
    )

    return ImpactReport(
        target_symbol_id=symbol_id,
        target_name=target_name,
        direct_dependents=direct,
        transitive_dependents=transitive,
        related_tests=related_tests,
        dependency_paths=paths,
        total_affected=len(direct) + len(transitive),
        cycles_detected=cycles_detected,
        dependency_path_nodes=path_nodes,
    )


def analyze_file_impact(
    repo_id: str,
    file_path: str,
    db: Session,
    max_depth: int = 4,
) -> ImpactReport:
    """Analyze the potential impact of modifying any symbol or module in ``file_path``."""
    symbols = (
        db.query(Symbol)
        .filter(Symbol.repository_id == repo_id, Symbol.file_path == file_path)
        .all()
    )
    if not symbols:
        return ImpactReport(
            target_symbol_id=file_path,
            target_name=file_path,
            direct_dependents=[],
            transitive_dependents=[],
            related_tests=[],
            dependency_paths=[],
            total_affected=0,
        )

    G = build_graph_from_db(repo_id, db)
    seed_ids = [s.id for s in symbols if s.id in G]
    module_sym = next((s for s in symbols if s.symbol_type == "module"), symbols[0])

    direct, transitive, related_tests, paths, path_nodes, cycles_detected = _run_reverse_bfs(
        G, seed_ids=seed_ids, exclude_ids=set(seed_ids), max_depth=max_depth
    )

    return ImpactReport(
        target_symbol_id=module_sym.id,
        target_name=file_path,
        direct_dependents=direct,
        transitive_dependents=transitive,
        related_tests=related_tests,
        dependency_paths=paths,
        total_affected=len(direct) + len(transitive),
        cycles_detected=cycles_detected,
        dependency_path_nodes=path_nodes,
    )
