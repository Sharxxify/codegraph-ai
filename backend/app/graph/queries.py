"""Graph traversal queries using NetworkX."""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Optional

import networkx as nx

logger = logging.getLogger(__name__)


def _edge_has_type(edge_data: dict, rel_type: str) -> bool:
    """Return True if an edge carries the given relationship_type."""
    if edge_data.get("relationship_type") == rel_type:
        return True
    return rel_type in edge_data.get("relationship_types", ())


def get_callers(G: nx.DiGraph, symbol_id: str) -> list[dict]:
    """Return all symbols that directly call the given symbol."""
    if symbol_id not in G:
        return []
    return [
        _edge_info(G, pred, symbol_id, G.edges[pred, symbol_id], "CALLS")
        for pred in G.predecessors(symbol_id)
        if _edge_has_type(G.edges[pred, symbol_id], "CALLS")
    ]


def get_callees(G: nx.DiGraph, symbol_id: str) -> list[dict]:
    """Return all symbols directly called by the given symbol."""
    if symbol_id not in G:
        return []
    return [
        _edge_info(G, symbol_id, succ, G.edges[symbol_id, succ], "CALLS")
        for succ in G.successors(symbol_id)
        if _edge_has_type(G.edges[symbol_id, succ], "CALLS")
    ]


def get_imports(G: nx.DiGraph, symbol_id: str) -> list[dict]:
    """Return symbols that the given symbol imports."""
    if symbol_id not in G:
        return []
    return [
        _edge_info(G, symbol_id, succ, G.edges[symbol_id, succ], "IMPORTS")
        for succ in G.successors(symbol_id)
        if _edge_has_type(G.edges[symbol_id, succ], "IMPORTS")
    ]


def get_importers(G: nx.DiGraph, symbol_id: str) -> list[dict]:
    """Return symbols that import the given symbol."""
    if symbol_id not in G:
        return []
    return [
        _edge_info(G, pred, symbol_id, G.edges[pred, symbol_id], "IMPORTS")
        for pred in G.predecessors(symbol_id)
        if _edge_has_type(G.edges[pred, symbol_id], "IMPORTS")
    ]


def get_related_tests(G: nx.DiGraph, symbol_id: str) -> list[dict]:
    """Return test symbols that reference the given symbol."""
    if symbol_id not in G:
        return []
    tests = []
    for pred in G.predecessors(symbol_id):
        edge = G.edges[pred, symbol_id]
        if _edge_has_type(edge, "TESTS"):
            info = _edge_info(G, pred, symbol_id, edge, "TESTS")
            info["is_test"] = True
            tests.append(info)
    return tests


def get_inheritance_chain(G: nx.DiGraph, symbol_id: str) -> list[dict]:
    """Return the inheritance chain for a class."""
    if symbol_id not in G:
        return []
    chain = []
    for succ in G.successors(symbol_id):
        if _edge_has_type(G.edges[symbol_id, succ], "INHERITS"):
            chain.append(_edge_info(G, symbol_id, succ, G.edges[symbol_id, succ], "INHERITS"))
    return chain


def get_neighborhood(G: nx.DiGraph, symbol_id: str, depth: int = 2) -> dict:
    """Return a neighborhood subgraph around a symbol up to a given depth."""
    if symbol_id not in G:
        return {"nodes": [], "edges": []}

    # BFS outward and inward
    nodes_in_scope: set[str] = {symbol_id}
    frontier = {symbol_id}
    for _ in range(depth):
        new_frontier: set[str] = set()
        for node in frontier:
            new_frontier.update(G.predecessors(node))
            new_frontier.update(G.successors(node))
        new_frontier -= nodes_in_scope
        nodes_in_scope.update(new_frontier)
        frontier = new_frontier

    subgraph = G.subgraph(nodes_in_scope)
    return _subgraph_to_dict(subgraph)


def get_symbols_in_file(G: nx.DiGraph, file_path: str) -> list[dict]:
    """Return all symbol nodes in a given file."""
    return [
        _node_info(G, node_id)
        for node_id, attrs in G.nodes(data=True)
        if attrs.get("file_path") == file_path
    ]


def find_paths(G: nx.DiGraph, source_id: str, target_id: str, max_paths: int = 5) -> list[list[str]]:
    """Find simple paths between two symbols."""
    try:
        paths = list(nx.all_simple_paths(G, source_id, target_id, cutoff=6))
        return paths[:max_paths]
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return []


def detect_circular_dependencies(G: nx.DiGraph) -> list[list[str]]:
    """Detect circular dependency cycles in the graph."""
    try:
        cycles = list(nx.simple_cycles(G))
        # Return only non-trivial cycles (more than 1 node)
        return [c for c in cycles if len(c) > 1]
    except Exception:
        return []


def detect_circular_module_dependencies(G: nx.DiGraph) -> list[list[dict]]:
    """
    Detect circular IMPORTS dependencies strictly between module nodes.

    Returns each cycle as an ordered list of node metadata dicts.
    """
    mod_graph = nx.DiGraph()
    for node_id, attrs in G.nodes(data=True):
        if attrs.get("symbol_type") == "module":
            mod_graph.add_node(node_id, **attrs)

    for s, t, data in G.edges(data=True):
        if s in mod_graph and t in mod_graph and _edge_has_type(data, "IMPORTS"):
            mod_graph.add_edge(s, t)

    try:
        raw_cycles = [c for c in nx.simple_cycles(mod_graph) if len(c) > 1]
    except Exception:
        return []

    return [[_node_info(G, nid) for nid in cycle] for cycle in raw_cycles]


def get_dependency_clusters(G: nx.DiGraph, min_size: int = 2, top_n: int = 10) -> list[dict]:
    """Return the largest weakly connected dependency clusters."""
    clusters = []
    for comp in nx.weakly_connected_components(G):
        if len(comp) >= min_size:
            nodes = [_node_info(G, nid) for nid in list(comp)[:25]]
            clusters.append({"size": len(comp), "sample_nodes": nodes})
    clusters.sort(key=lambda c: c["size"], reverse=True)
    return clusters[:top_n]


def get_highly_connected_nodes(G: nx.DiGraph, top_n: int = 10) -> list[dict]:
    """Return the top-N most connected nodes by total degree."""
    degrees = sorted(
        ((node, G.in_degree(node) + G.out_degree(node)) for node in G.nodes()),
        key=lambda x: x[1],
        reverse=True,
    )
    result = []
    for node_id, degree in degrees[:top_n]:
        info = _node_info(G, node_id)
        info["total_degree"] = degree
        info["in_degree"] = G.in_degree(node_id)
        info["out_degree"] = G.out_degree(node_id)
        result.append(info)
    return result


def get_isolated_nodes(G: nx.DiGraph) -> list[dict]:
    """Return nodes with no edges."""
    return [
        _node_info(G, node_id)
        for node_id in nx.isolates(G)
    ]


def _node_info(G: nx.DiGraph, node_id: str) -> dict:
    attrs = G.nodes.get(node_id, {})
    return {
        "id": node_id,
        **attrs,
    }


def _edge_info(
    G: nx.DiGraph,
    source: str,
    target: str,
    edge_data: dict,
    rel_override: Optional[str] = None,
) -> dict:
    return {
        "source": _node_info(G, source),
        "target": _node_info(G, target),
        "relationship_type": rel_override or edge_data.get("relationship_type", ""),
        "confidence": edge_data.get("confidence", 1.0),
        "source_file": edge_data.get("source_file"),
        "source_line": edge_data.get("source_line"),
    }


def _subgraph_to_dict(G: nx.DiGraph) -> dict:
    nodes = [_node_info(G, n) for n in G.nodes()]
    edges = [
        {
            "source": s,
            "target": t,
            **data,
        }
        for s, t, data in G.edges(data=True)
    ]
    return {"nodes": nodes, "edges": edges}
