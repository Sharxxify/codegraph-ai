"""Unit tests for graph construction and traversal."""
from __future__ import annotations

import pytest
import networkx as nx

from app.graph.queries import (
    detect_circular_dependencies,
    get_callers,
    get_callees,
    get_highly_connected_nodes,
    get_isolated_nodes,
    get_related_tests,
    find_paths,
)


def build_test_graph() -> nx.DiGraph:
    """Build a small test graph with known structure."""
    G = nx.DiGraph()

    # Nodes: function, class, test
    nodes = [
        ("f1", {"name": "calculate_price", "qualified_name": "calculate_price", "symbol_type": "function", "file_path": "pricing.py", "start_line": 5, "end_line": 10, "is_test": False, "language": "python"}),
        ("f2", {"name": "apply_tax", "qualified_name": "apply_tax", "symbol_type": "function", "file_path": "pricing.py", "start_line": 12, "end_line": 15, "is_test": False, "language": "python"}),
        ("f3", {"name": "checkout", "qualified_name": "Order.checkout", "symbol_type": "method", "file_path": "order.py", "start_line": 20, "end_line": 30, "is_test": False, "language": "python"}),
        ("t1", {"name": "test_calculate_price", "qualified_name": "test_calculate_price", "symbol_type": "function", "file_path": "test_pricing.py", "start_line": 1, "end_line": 5, "is_test": True, "language": "python"}),
        ("isolated", {"name": "orphan", "qualified_name": "orphan", "symbol_type": "function", "file_path": "misc.py", "start_line": 1, "end_line": 3, "is_test": False, "language": "python"}),
    ]
    G.add_nodes_from(nodes)

    # Edges
    G.add_edge("f3", "f1", relationship_type="CALLS", confidence=1.0, source_file="order.py", source_line=25)
    G.add_edge("f3", "f2", relationship_type="CALLS", confidence=1.0, source_file="order.py", source_line=26)
    G.add_edge("t1", "f1", relationship_type="TESTS", confidence=0.8, source_file="test_pricing.py", source_line=3)

    return G


def build_cycle_graph() -> nx.DiGraph:
    """Build a graph with a circular dependency."""
    G = nx.DiGraph()
    G.add_nodes_from([
        ("a", {"name": "module_a", "qualified_name": "module_a", "symbol_type": "function", "file_path": "a.py", "start_line": 1, "end_line": 5, "is_test": False, "language": "python"}),
        ("b", {"name": "module_b", "qualified_name": "module_b", "symbol_type": "function", "file_path": "b.py", "start_line": 1, "end_line": 5, "is_test": False, "language": "python"}),
        ("c", {"name": "module_c", "qualified_name": "module_c", "symbol_type": "function", "file_path": "c.py", "start_line": 1, "end_line": 5, "is_test": False, "language": "python"}),
    ])
    G.add_edge("a", "b", relationship_type="CALLS", confidence=1.0)
    G.add_edge("b", "c", relationship_type="CALLS", confidence=1.0)
    G.add_edge("c", "a", relationship_type="CALLS", confidence=1.0)  # cycle
    return G


class TestGraphQueries:
    def test_get_callers(self):
        G = build_test_graph()
        callers = get_callers(G, "f1")
        assert len(callers) == 1
        assert callers[0]["source"]["name"] == "checkout"

    def test_get_callees(self):
        G = build_test_graph()
        callees = get_callees(G, "f3")
        names = [c["target"]["name"] for c in callees]
        assert "calculate_price" in names
        assert "apply_tax" in names

    def test_get_related_tests(self):
        G = build_test_graph()
        tests = get_related_tests(G, "f1")
        assert len(tests) == 1
        assert tests[0]["source"]["name"] == "test_calculate_price"

    def test_isolated_nodes(self):
        G = build_test_graph()
        isolated = get_isolated_nodes(G)
        names = [n["name"] for n in isolated]
        assert "orphan" in names

    def test_highly_connected(self):
        G = build_test_graph()
        connected = get_highly_connected_nodes(G, top_n=3)
        assert len(connected) <= 3
        # f1 has 2 incoming edges (one CALLS, one TESTS), so it should rank high
        top_names = [n["name"] for n in connected]
        assert "calculate_price" in top_names or "checkout" in top_names

    def test_find_paths(self):
        G = build_test_graph()
        paths = find_paths(G, "f3", "f1")
        assert len(paths) >= 1
        assert paths[0][0] == "f3"
        assert paths[0][-1] == "f1"

    def test_no_path(self):
        G = build_test_graph()
        paths = find_paths(G, "f1", "f3")  # reverse direction
        assert paths == []

    def test_detect_circular_dependencies(self):
        G = build_cycle_graph()
        cycles = detect_circular_dependencies(G)
        assert len(cycles) > 0
        # All cycles should have > 1 node
        for cycle in cycles:
            assert len(cycle) > 1

    def test_no_cycles_in_dag(self):
        G = build_test_graph()
        cycles = detect_circular_dependencies(G)
        assert cycles == []

    def test_unknown_node_callers(self):
        G = build_test_graph()
        callers = get_callers(G, "nonexistent")
        assert callers == []
