"""Graph builder: constructs NetworkX graph from parsed symbols and stores edges in DB."""
from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Optional

import networkx as nx
from sqlalchemy.orm import Session

from app.models import GraphEdge, Symbol

logger = logging.getLogger(__name__)

# Relationship type constants
CALLS = "CALLS"
IMPORTS = "IMPORTS"
INHERITS = "INHERITS"
CONTAINS = "CONTAINS"
TESTS = "TESTS"
EXPORTS = "EXPORTS"

# Generic names that should not be blindly linked across unrelated files when ambiguous
_COMMON_METHOD_NAMES = frozenset(
    {
        "__init__",
        "__str__",
        "__repr__",
        "constructor",
        "render",
        "toString",
        "valueOf",
        "get",
        "set",
        "run",
        "main",
        "init",
        "setup",
        "cleanup",
        "close",
        "save",
        "update",
        "delete",
        "create",
    }
)


def build_graph_from_db(repo_id: str, db: Session) -> nx.DiGraph:
    """
    Reconstruct a NetworkX DiGraph from persisted symbols and edges.

    Node attributes: id, name, qualified_name, symbol_type, file_path, start_line, end_line.
    Edge attributes: relationship_type, confidence.
    """
    G = nx.DiGraph()

    symbols = db.query(Symbol).filter(Symbol.repository_id == repo_id).all()
    for sym in symbols:
        G.add_node(
            sym.id,
            name=sym.name,
            qualified_name=sym.qualified_name,
            symbol_type=sym.symbol_type,
            file_path=sym.file_path,
            start_line=sym.start_line,
            end_line=sym.end_line,
            is_test=sym.is_test,
            language=sym.language,
        )

    edges = db.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).all()
    for edge in edges:
        if G.has_edge(edge.source_symbol_id, edge.target_symbol_id):
            existing = G.edges[edge.source_symbol_id, edge.target_symbol_id]
            rel_types = existing.setdefault("relationship_types", [existing["relationship_type"]])
            if edge.relationship_type not in rel_types:
                rel_types.append(edge.relationship_type)
        else:
            G.add_edge(
                edge.source_symbol_id,
                edge.target_symbol_id,
                relationship_type=edge.relationship_type,
                relationship_types=[edge.relationship_type],
                confidence=edge.confidence,
                source_file=edge.source_file,
                source_line=edge.source_line,
            )

    logger.info(
        "Built graph for repo %s: %d nodes, %d edges",
        repo_id,
        G.number_of_nodes(),
        G.number_of_edges(),
    )
    return G


def _resolve_python_module(
    source_file: str,
    mod_spec: str,
    file_to_module: dict[str, Symbol],
    dotted_to_module: dict[str, Symbol],
) -> Optional[Symbol]:
    """Resolve a Python import specifier (relative or dotted) to a module Symbol."""
    if not mod_spec:
        return None

    # Handle relative imports: '.utils', '..models.user', '.'
    if mod_spec.startswith("."):
        dots = len(mod_spec) - len(mod_spec.lstrip("."))
        remainder = mod_spec[dots:]
        base_dir = PurePosixPath(source_file).parent
        for _ in range(dots - 1):
            base_dir = base_dir.parent
        rel_parts = remainder.replace(".", "/") if remainder else ""
        candidate_base = (base_dir / rel_parts).as_posix() if rel_parts else base_dir.as_posix()
        candidate_base = candidate_base.lstrip("./")
        for suffix in (".py", "/__init__.py"):
            cand_path = f"{candidate_base}{suffix}" if candidate_base else "__init__.py"
            if cand_path in file_to_module:
                return file_to_module[cand_path]
        return None

    # Exact dotted module match (e.g., app.core.security)
    if mod_spec in dotted_to_module:
        return dotted_to_module[mod_spec]

    # Package __init__ match
    init_key = f"{mod_spec}.__init__"
    if init_key in dotted_to_module:
        return dotted_to_module[init_key]

    # Conservative suffix match when repo lives under a subfolder (e.g., backend/app/core/security.py)
    suffix_matches = [
        mod
        for dotted, mod in dotted_to_module.items()
        if dotted.endswith(f".{mod_spec}") or dotted.endswith(f".{mod_spec}.__init__")
    ]
    if len(suffix_matches) == 1:
        return suffix_matches[0]

    return None


def _resolve_ts_module(
    source_file: str,
    mod_spec: str,
    file_to_module: dict[str, Symbol],
) -> Optional[Symbol]:
    """Resolve a relative TypeScript/JavaScript import path to a module Symbol."""
    if not mod_spec or not mod_spec.startswith("."):
        return None

    base_dir = PurePosixPath(source_file).parent
    joined = PurePosixPath(base_dir / mod_spec)

    # Normalize '..' segments cleanly in POSIX
    parts: list[str] = []
    for part in joined.parts:
        if part in ("", "."):
            continue
        if part == "..":
            if parts:
                parts.pop()
            else:
                return None  # Escapes repo root
        else:
            parts.append(part)

    normalized = "/".join(parts)
    if normalized in file_to_module:
        return file_to_module[normalized]

    extensions = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
    for ext in extensions:
        cand = f"{normalized}{ext}"
        if cand in file_to_module:
            return file_to_module[cand]
    for ext in extensions:
        cand = f"{normalized}/index{ext}"
        if cand in file_to_module:
            return file_to_module[cand]

    return None


def _resolve_call_targets(
    caller: Symbol,
    called_name: str,
    file_symbols: dict[str, list[Symbol]],
    file_qname_map: dict[tuple[str, str], Symbol],
    imported_modules_by_file: dict[str, list[Symbol]],
    imported_symbol_by_file: dict[tuple[str, str], list[Symbol]],
    name_to_symbols: dict[str, list[Symbol]],
) -> list[tuple[Symbol, float]]:
    """
    Conservatively resolve a called function/method name to target Symbol(s).

    Resolution priority:
    1. Enclosing class method (ClassName.called_name in same file)
    2. Same-file symbol match
    3. Explicitly imported symbol match
    4. Unique match inside imported modules
    5. Unambiguous single-definition match in the repository (excluding generic names)
    """
    results: list[tuple[Symbol, float]] = []

    # 1. Enclosing class method
    parent_qname = getattr(caller, "_parsed_parent_qname", None)
    if caller.symbol_type == "method" and parent_qname:
        method_target = file_qname_map.get((caller.file_path, f"{parent_qname}.{called_name}"))
        if method_target and method_target.id != caller.id:
            return [(method_target, 0.95)]

    # 2. Same-file symbol match (non-module)
    same_file_matches = [
        s
        for s in file_symbols.get(caller.file_path, [])
        if s.symbol_type != "module" and s.name == called_name and s.id != caller.id
    ]
    if same_file_matches:
        return [(s, 1.0) for s in same_file_matches]

    # 3. Explicitly imported symbol match (e.g., from x import called_name)
    explicit_matches = [
        s
        for s in imported_symbol_by_file.get((caller.file_path, called_name), [])
        if s.id != caller.id
    ]
    if explicit_matches:
        return [(s, 1.0) for s in explicit_matches]

    # 4. Symbol defined inside one of the modules imported by caller's file
    imported_mods = imported_modules_by_file.get(caller.file_path, [])
    imported_mod_files = {m.file_path for m in imported_mods}
    mod_matches = [
        s
        for s in name_to_symbols.get(called_name, [])
        if s.file_path in imported_mod_files and s.symbol_type != "module" and s.id != caller.id
    ]
    if len(mod_matches) == 1:
        return [(mod_matches[0], 0.85)]

    # 5. Unambiguous global match (only when unique and not a generic name)
    if called_name not in _COMMON_METHOD_NAMES:
        global_matches = [
            s
            for s in name_to_symbols.get(called_name, [])
            if s.symbol_type != "module" and s.id != caller.id
        ]
        if len(global_matches) == 1:
            return [(global_matches[0], 0.75)]

    return results


def add_edges_from_symbols(
    repo_id: str,
    symbols: list[Symbol],
    db: Session,
) -> int:
    """
    Create graph edges from parsed symbol relationships.

    Builds CONTAINS, IMPORTS, EXPORTS, INHERITS, CALLS, and TESTS edges conservatively.
    Returns the number of edges created.
    """
    name_to_symbols: dict[str, list[Symbol]] = {}
    file_symbols: dict[str, list[Symbol]] = {}
    file_qname_map: dict[tuple[str, str], Symbol] = {}
    file_to_module: dict[str, Symbol] = {}
    dotted_to_module: dict[str, Symbol] = {}

    for sym in symbols:
        name_to_symbols.setdefault(sym.name, []).append(sym)
        file_symbols.setdefault(sym.file_path, []).append(sym)
        file_qname_map[(sym.file_path, sym.qualified_name)] = sym
        if sym.symbol_type == "module":
            file_to_module[sym.file_path] = sym
            if sym.language == "python":
                dotted_to_module[sym.qualified_name] = sym

    existing_edges: set[tuple[str, str, str]] = {
        (e.source_symbol_id, e.target_symbol_id, e.relationship_type)
        for e in db.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).all()
    }

    new_edges: list[GraphEdge] = []

    def _add_edge(
        src_id: str,
        tgt_id: str,
        rel_type: str,
        src_file: Optional[str] = None,
        src_line: Optional[int] = None,
        confidence: float = 1.0,
    ) -> None:
        if src_id == tgt_id:
            return
        key = (src_id, tgt_id, rel_type)
        if key not in existing_edges:
            existing_edges.add(key)
            new_edges.append(
                GraphEdge(
                    repository_id=repo_id,
                    source_symbol_id=src_id,
                    target_symbol_id=tgt_id,
                    relationship_type=rel_type,
                    source_file=src_file,
                    source_line=src_line,
                    confidence=confidence,
                )
            )

    # Pass 1: CONTAINS, IMPORTS, EXPORTS edges (from modules & classes)
    imported_modules_by_file: dict[str, list[Symbol]] = {}
    imported_symbol_by_file: dict[tuple[str, str], list[Symbol]] = {}

    for sym in symbols:
        # CONTAINS: module -> top-level symbol, class -> method
        if sym.symbol_type != "module":
            parent_qname = getattr(sym, "_parsed_parent_qname", None)
            if parent_qname and (sym.file_path, parent_qname) in file_qname_map:
                parent_sym = file_qname_map[(sym.file_path, parent_qname)]
                _add_edge(parent_sym.id, sym.id, CONTAINS, src_file=sym.file_path, src_line=sym.start_line)
            elif sym.file_path in file_to_module and sym.symbol_type in ("function", "class"):
                mod_sym = file_to_module[sym.file_path]
                _add_edge(mod_sym.id, sym.id, CONTAINS, src_file=sym.file_path, src_line=sym.start_line)

        if sym.symbol_type == "module":
            # EXPORTS: module -> exported symbol in the same file
            for exp_name in getattr(sym, "_parsed_exports", []):
                for candidate in file_symbols.get(sym.file_path, []):
                    if candidate.symbol_type != "module" and candidate.name == exp_name:
                        _add_edge(sym.id, candidate.id, EXPORTS, src_file=sym.file_path, src_line=candidate.start_line)

            # IMPORTS: module -> imported module / imported symbol
            bindings: list[tuple[str, str]] = getattr(sym, "_parsed_import_bindings", [])
            if not bindings:
                bindings = [(imp, "*") for imp in getattr(sym, "_parsed_imports", [])]

            for mod_spec, imp_name in bindings:
                target_mod: Optional[Symbol] = None
                if sym.language == "python":
                    target_mod = _resolve_python_module(sym.file_path, mod_spec, file_to_module, dotted_to_module)
                else:
                    target_mod = _resolve_ts_module(sym.file_path, mod_spec, file_to_module)

                if target_mod:
                    imported_modules_by_file.setdefault(sym.file_path, []).append(target_mod)
                    _add_edge(sym.id, target_mod.id, IMPORTS, src_file=sym.file_path, confidence=1.0)

                    if imp_name and imp_name != "*":
                        for target_sym in file_symbols.get(target_mod.file_path, []):
                            if target_sym.symbol_type != "module" and target_sym.name == imp_name:
                                imported_symbol_by_file.setdefault((sym.file_path, imp_name), []).append(target_sym)
                                _add_edge(sym.id, target_sym.id, IMPORTS, src_file=sym.file_path, confidence=1.0)

    # Pass 2: INHERITS, CALLS, TESTS edges
    for sym in symbols:
        # INHERITS edges: class -> base class
        for base_name in getattr(sym, "_parsed_base_classes", []):
            # Strip module prefix if e.g. models.Base
            simple_base = base_name.split(".")[-1]
            targets = _resolve_call_targets(
                sym,
                simple_base,
                file_symbols,
                file_qname_map,
                imported_modules_by_file,
                imported_symbol_by_file,
                name_to_symbols,
            )
            for target, conf in targets:
                if target.symbol_type == "class":
                    _add_edge(sym.id, target.id, INHERITS, src_file=sym.file_path, src_line=sym.start_line, confidence=conf)

        # CALLS and TESTS edges
        for called_name in getattr(sym, "_parsed_calls", []):
            targets = _resolve_call_targets(
                sym,
                called_name,
                file_symbols,
                file_qname_map,
                imported_modules_by_file,
                imported_symbol_by_file,
                name_to_symbols,
            )
            for target, conf in targets:
                _add_edge(sym.id, target.id, CALLS, src_file=sym.file_path, src_line=sym.start_line, confidence=conf)
                if sym.is_test and not target.is_test and not called_name.lower().startswith("test"):
                    _add_edge(sym.id, target.id, TESTS, src_file=sym.file_path, src_line=sym.start_line, confidence=min(conf, 0.9))

    if new_edges:
        db.bulk_save_objects(new_edges)
        db.commit()
        logger.info("Added %d edges for repo %s", len(new_edges), repo_id)

    return len(new_edges)
