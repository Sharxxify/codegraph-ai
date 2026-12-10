"""Tree-sitter Python parser.

Extracts: functions, classes, methods, imports, function calls.

Limitations (documented):
- Dynamic calls via getattr(), functools.partial, etc. are not detected.
- Calls through dependency injection containers are not detected.
- Calls to built-ins are included in the call list (no filtering for MVP).
"""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

import tree_sitter_python as tspython
from tree_sitter import Language, Node, Parser

from app.ingestion.parsers.base_parser import BaseParser, ParseResult, ParsedSymbol

logger = logging.getLogger(__name__)

PY_LANGUAGE = Language(tspython.language())

# Test function/class detection patterns
_TEST_PREFIXES = ("test_", "Test")


def _is_test_name(name: str) -> bool:
    return any(name.startswith(p) for p in _TEST_PREFIXES)


def _node_text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _first_docstring_in_children(children: list[Node], source: bytes) -> Optional[str]:
    """Return the first string literal inside an expression_statement, if any."""
    for stmt in children:
        if stmt.type == "expression_statement":
            for expr in stmt.children:
                if expr.type == "string":
                    raw = _node_text(expr, source)
                    return raw.strip("'\"").strip('"""').strip("'''")[:500]
            break
    return None


def _get_docstring(node: Node, source: bytes) -> Optional[str]:
    """Extract the first string literal from a function/class body as a docstring."""
    for child in node.children:
        if child.type == "block":
            return _first_docstring_in_children(child.children, source)
    return None


def _get_module_docstring(root_node: Node, source: bytes) -> Optional[str]:
    """Extract a leading module docstring from the AST root."""
    return _first_docstring_in_children(root_node.children, source)


def _extract_calls(node: Node, source: bytes) -> list[str]:
    """Recursively extract called function names from a node."""
    calls: list[str] = []
    _collect_calls(node, source, calls)
    # Deduplicate while preserving order
    seen: set[str] = set()
    result: list[str] = []
    for c in calls:
        if c not in seen:
            seen.add(c)
            result.append(c)
    return result


def _collect_calls(node: Node, source: bytes, calls: list[str]) -> None:
    if node.type == "call":
        func_node = node.child_by_field_name("function")
        if func_node is not None:
            if func_node.type == "identifier":
                calls.append(_node_text(func_node, source))
            elif func_node.type == "attribute":
                # e.g. obj.method — capture the attribute name
                attr = func_node.child_by_field_name("attribute")
                if attr is not None:
                    calls.append(_node_text(attr, source))
    for child in node.children:
        _collect_calls(child, source, calls)


def _extract_imports(node: Node, source: bytes) -> tuple[list[str], list[tuple[str, str]]]:
    """
    Extract import module strings and (module_spec, imported_name) bindings.
    """
    imports: list[str] = []
    bindings: list[tuple[str, str]] = []

    if node.type == "import_statement":
        for child in node.children:
            if child.type == "dotted_name":
                mod = _node_text(child, source)
                imports.append(mod)
                bindings.append((mod, "*"))
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                if name_node:
                    mod = _node_text(name_node, source)
                    imports.append(mod)
                    bindings.append((mod, "*"))
    elif node.type == "import_from_statement":
        module_node = node.child_by_field_name("module_name")
        mod_spec = _node_text(module_node, source) if module_node else ""
        if mod_spec:
            imports.append(mod_spec)

        # Collect imported names after the 'import' keyword
        seen_import_kw = False
        for child in node.children:
            if child.type == "import":
                seen_import_kw = True
                continue
            if not seen_import_kw:
                continue
            if child.type == "dotted_name":
                bindings.append((mod_spec, _node_text(child, source)))
            elif child.type == "aliased_import":
                name_node = child.child_by_field_name("name")
                if name_node:
                    bindings.append((mod_spec, _node_text(name_node, source)))
            elif child.type == "wildcard_import":
                bindings.append((mod_spec, "*"))

    return imports, bindings


def _extract_python_all(root_node: Node, source: bytes) -> list[str]:
    """Extract string literals from top-level __all__ = [...] if present."""
    exports: list[str] = []
    for child in root_node.children:
        if child.type == "expression_statement":
            for sub in child.children:
                if sub.type == "assignment":
                    left = sub.child_by_field_name("left")
                    right = sub.child_by_field_name("right")
                    if left and right and _node_text(left, source) == "__all__":
                        for elem in right.children:
                            if elem.type == "string":
                                val = _node_text(elem, source).strip("'\"")
                                if val:
                                    exports.append(val)
    return exports


class PythonParser(BaseParser):
    """Tree-sitter-based Python source file parser."""

    def __init__(self) -> None:
        self._parser = Parser(PY_LANGUAGE)

    @property
    def supported_languages(self) -> list[str]:
        return ["python"]

    def parse_file(self, file_path: Path, repo_root: Path) -> ParseResult:
        resolved_file = file_path.resolve()
        resolved_root = repo_root.resolve()
        rel_path = resolved_file.relative_to(resolved_root).as_posix()
        try:
            source_bytes = resolved_file.read_bytes()
        except OSError as exc:
            return ParseResult(
                file_path=rel_path,
                language="python",
                symbols=[],
                errors=[f"Cannot read file: {exc}"],
            )

        try:
            tree = self._parser.parse(source_bytes)
        except Exception as exc:
            return ParseResult(
                file_path=rel_path,
                language="python",
                symbols=[],
                errors=[f"Tree-sitter parse error: {exc}"],
            )

        symbols: list[ParsedSymbol] = []
        errors: list[str] = []

        module_name = rel_path.replace("/", ".").removesuffix(".py")
        lines = source_bytes.decode("utf-8", errors="replace").splitlines()
        line_count = max(1, len(lines))
        is_test_file = Path(rel_path).name.startswith("test_") or rel_path.endswith("_test.py")

        # Module-level imports & exports
        module_imports: list[str] = []
        import_bindings: list[tuple[str, str]] = []
        self._collect_module_imports(tree.root_node, source_bytes, module_imports, import_bindings)
        exports = _extract_python_all(tree.root_node, source_bytes)

        # Emit module symbol
        module_snippet = "\n".join(lines[:40])[:1500] or rel_path
        module_doc = _get_module_docstring(tree.root_node, source_bytes)
        symbols.append(
            ParsedSymbol(
                file_path=rel_path,
                name=Path(rel_path).stem,
                qualified_name=module_name,
                symbol_type="module",
                start_line=1,
                end_line=line_count,
                source_snippet=module_snippet,
                docstring=module_doc,
                is_test=is_test_file,
                language="python",
                imports=module_imports,
                import_bindings=import_bindings,
                exports=exports,
            )
        )

        # Top-level definitions
        self._collect_definitions(
            node=tree.root_node,
            source=source_bytes,
            rel_path=rel_path,
            symbols=symbols,
            class_name=None,
            module_name=module_name,
            module_imports=module_imports,
            import_bindings=import_bindings,
        )

        # If no explicit __all__, treat public top-level functions/classes as module exports
        if not exports:
            symbols[0].exports = [
                s.name
                for s in symbols[1:]
                if s.parent_qualified_name == module_name and not s.name.startswith("_")
            ]

        return ParseResult(
            file_path=rel_path,
            language="python",
            symbols=symbols,
            errors=errors,
            module_name=module_name,
        )

    def _collect_module_imports(
        self,
        node: Node,
        source: bytes,
        imports: list[str],
        bindings: list[tuple[str, str]],
    ) -> None:
        for child in node.children:
            if child.type in ("import_statement", "import_from_statement"):
                imp, bind = _extract_imports(child, source)
                imports.extend(imp)
                bindings.extend(bind)

    def _collect_definitions(
        self,
        node: Node,
        source: bytes,
        rel_path: str,
        symbols: list[ParsedSymbol],
        class_name: Optional[str],
        module_name: str,
        module_imports: list[str],
        import_bindings: list[tuple[str, str]],
    ) -> None:
        for child in node.children:
            if child.type == "function_definition":
                sym = self._parse_function(
                    child, source, rel_path, class_name, module_name, module_imports, import_bindings
                )
                symbols.append(sym)
                # Recurse into nested functions (keep outer class context)
                self._collect_definitions(
                    child, source, rel_path, symbols, class_name, module_name, module_imports, import_bindings
                )

            elif child.type == "class_definition":
                sym = self._parse_class(
                    child, source, rel_path, module_name, module_imports, import_bindings
                )
                symbols.append(sym)
                # Recurse into class body for methods
                body = child.child_by_field_name("body")
                if body:
                    self._collect_definitions(
                        body, source, rel_path, symbols, sym.name, module_name, module_imports, import_bindings
                    )

            elif child.type == "decorated_definition":
                # Recurse directly into the decorated_definition children once
                self._collect_definitions(
                    child, source, rel_path, symbols, class_name, module_name, module_imports, import_bindings
                )

    def _parse_function(
        self,
        node: Node,
        source: bytes,
        rel_path: str,
        class_name: Optional[str],
        module_name: str,
        module_imports: list[str],
        import_bindings: list[tuple[str, str]],
    ) -> ParsedSymbol:
        name_node = node.child_by_field_name("name")
        name = _node_text(name_node, source) if name_node else "<unknown>"
        qualified = f"{class_name}.{name}" if class_name else name

        start_line = node.start_point[0] + 1  # 1-based
        end_line = node.end_point[0] + 1
        snippet = _node_text(node, source)[:2000]

        docstring = _get_docstring(node, source)
        calls = _extract_calls(node, source)
        symbol_type = "method" if class_name else "function"
        is_test = _is_test_name(name)

        # Decorators
        decorators: list[str] = []
        if node.parent and node.parent.type == "decorated_definition":
            for sibling in node.parent.children:
                if sibling.type == "decorator":
                    decorators.append(_node_text(sibling, source).strip())

        return ParsedSymbol(
            file_path=rel_path,
            name=name,
            qualified_name=qualified,
            symbol_type=symbol_type,
            start_line=start_line,
            end_line=end_line,
            source_snippet=snippet,
            docstring=docstring,
            is_test=is_test,
            language="python",
            calls=calls,
            imports=module_imports,
            import_bindings=import_bindings,
            decorators=decorators,
            parent_qualified_name=class_name or module_name,
        )

    def _parse_class(
        self,
        node: Node,
        source: bytes,
        rel_path: str,
        module_name: str,
        module_imports: list[str],
        import_bindings: list[tuple[str, str]],
    ) -> ParsedSymbol:
        name_node = node.child_by_field_name("name")
        name = _node_text(name_node, source) if name_node else "<unknown>"

        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        snippet = _node_text(node, source)[:2000]
        docstring = _get_docstring(node, source)

        # Base classes (INHERITS edges)
        base_classes: list[str] = []
        args_node = node.child_by_field_name("superclasses")
        if args_node:
            for arg in args_node.children:
                if arg.type not in (",", "(", ")"):
                    base_classes.append(_node_text(arg, source).strip())

        is_test = _is_test_name(name)

        return ParsedSymbol(
            file_path=rel_path,
            name=name,
            qualified_name=name,
            symbol_type="class",
            start_line=start_line,
            end_line=end_line,
            source_snippet=snippet,
            docstring=docstring,
            is_test=is_test,
            language="python",
            imports=module_imports,
            import_bindings=import_bindings,
            base_classes=base_classes,
            parent_qualified_name=module_name,
        )
