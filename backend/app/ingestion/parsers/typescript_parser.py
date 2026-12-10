"""Tree-sitter TypeScript/JavaScript parser.

Extracts: functions, arrow functions, classes, methods, imports/exports, calls.

Limitations (documented):
- Dynamic imports (import()) are detected as calls but not resolved as module references.
- this.method() calls are included but 'this' is not resolved to the class instance.
- TypeScript generics and decorators are handled at the AST level but type information is not tracked.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import tree_sitter_typescript as tsts
from tree_sitter import Language, Node, Parser

from app.ingestion.parsers.base_parser import BaseParser, ParseResult, ParsedSymbol

logger = logging.getLogger(__name__)

TS_LANGUAGE = Language(tsts.language_typescript())
TSX_LANGUAGE = Language(tsts.language_tsx())

_TEST_PREFIXES = ("test", "it", "describe", "spec")


def _is_test_name(name: str) -> bool:
    lower = name.lower()
    return any(lower.startswith(p) or lower == p for p in _TEST_PREFIXES)


def _node_text(node: Node, source: bytes) -> str:
    return source[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _extract_ts_calls(node: Node, source: bytes) -> list[str]:
    calls: list[str] = []
    _collect_ts_calls(node, source, calls)
    seen: set[str] = set()
    result: list[str] = []
    for c in calls:
        if c not in seen:
            seen.add(c)
            result.append(c)
    return result


def _collect_ts_calls(node: Node, source: bytes, calls: list[str]) -> None:
    if node.type == "call_expression":
        func_node = node.child_by_field_name("function")
        if func_node is not None:
            if func_node.type == "identifier":
                calls.append(_node_text(func_node, source))
            elif func_node.type == "member_expression":
                prop = func_node.child_by_field_name("property")
                if prop:
                    calls.append(_node_text(prop, source))
    for child in node.children:
        _collect_ts_calls(child, source, calls)


def _extract_ts_imports(node: Node, source: bytes) -> tuple[list[str], list[tuple[str, str]]]:
    """Extract TS/JS import specifiers and (module_spec, imported_name) bindings."""
    imports: list[str] = []
    bindings: list[tuple[str, str]] = []
    if node.type in ("import_statement", "import_declaration"):
        source_node = node.child_by_field_name("source")
        if source_node:
            mod_spec = _node_text(source_node, source).strip("'\"")
            imports.append(mod_spec)
            names_found: list[str] = []
            _collect_ts_import_names(node, source, names_found)
            if names_found:
                for n in names_found:
                    bindings.append((mod_spec, n))
            else:
                bindings.append((mod_spec, "*"))
    return imports, bindings


def _collect_ts_import_names(node: Node, source: bytes, names: list[str]) -> None:
    """Collect imported identifiers from a TS import_clause."""
    for child in node.children:
        if child.type == "import_clause":
            for sub in child.children:
                if sub.type == "identifier":
                    names.append(_node_text(sub, source))
                elif sub.type == "named_imports":
                    for spec in sub.children:
                        if spec.type == "import_specifier":
                            orig = spec.child_by_field_name("name")
                            if orig:
                                names.append(_node_text(orig, source))
                elif sub.type == "namespace_import":
                    names.append("*")


def _extract_ts_exports(root_node: Node, source: bytes) -> list[str]:
    """Extract exported symbol names from top-level export statements."""
    exports: list[str] = []
    for child in root_node.children:
        if child.type != "export_statement":
            continue
        for echild in child.children:
            if echild.type in ("function_declaration", "class_declaration", "abstract_class_declaration", "interface_declaration", "type_alias_declaration"):
                name_node = echild.child_by_field_name("name")
                if name_node:
                    exports.append(_node_text(name_node, source))
            elif echild.type in ("lexical_declaration", "variable_declaration"):
                for decl in echild.children:
                    if decl.type == "variable_declarator":
                        n = decl.child_by_field_name("name")
                        if n:
                            exports.append(_node_text(n, source))
            elif echild.type == "export_clause":
                for spec in echild.children:
                    if spec.type == "export_specifier":
                        n = spec.child_by_field_name("name")
                        if n:
                            exports.append(_node_text(n, source))
    return exports


def _get_js_docstring(node: Node, source: bytes) -> Optional[str]:
    """Return JSDoc-style comment preceding a node, if any."""
    # Look for comment siblings before the node
    parent = node.parent
    if parent is None:
        return None
    for i, child in enumerate(parent.children):
        if child.id == node.id and i > 0:
            prev = parent.children[i - 1]
            if prev.type in ("comment", "jsdoc"):
                text = _node_text(prev, source).strip()
                return text[:500]
    return None


class TypeScriptParser(BaseParser):
    """Tree-sitter TypeScript/JavaScript parser."""

    def __init__(self) -> None:
        self._ts_parser = Parser(TS_LANGUAGE)
        self._tsx_parser = Parser(TSX_LANGUAGE)

    @property
    def supported_languages(self) -> list[str]:
        return ["typescript", "javascript"]

    def parse_file(self, file_path: Path, repo_root: Path) -> ParseResult:
        resolved_file = file_path.resolve()
        resolved_root = repo_root.resolve()
        rel_path = resolved_file.relative_to(resolved_root).as_posix()
        try:
            source_bytes = resolved_file.read_bytes()
        except OSError as exc:
            return ParseResult(
                file_path=rel_path,
                language="typescript",
                symbols=[],
                errors=[f"Cannot read file: {exc}"],
            )

        ext = resolved_file.suffix.lower()
        language = "typescript" if ext in (".ts", ".tsx") else "javascript"
        parser = self._tsx_parser if ext == ".tsx" else self._ts_parser

        try:
            tree = parser.parse(source_bytes)
        except Exception as exc:
            return ParseResult(
                file_path=rel_path,
                language=language,
                symbols=[],
                errors=[f"Tree-sitter parse error: {exc}"],
            )

        symbols: list[ParsedSymbol] = []
        module_imports: list[str] = []
        import_bindings: list[tuple[str, str]] = []

        self._collect_module_imports(tree.root_node, source_bytes, module_imports, import_bindings)
        exports = _extract_ts_exports(tree.root_node, source_bytes)

        lines = source_bytes.decode("utf-8", errors="replace").splitlines()
        line_count = max(1, len(lines))
        lower_rel = rel_path.lower()
        is_test_file = ".test." in lower_rel or ".spec." in lower_rel or "__tests__" in lower_rel
        module_snippet = "\n".join(lines[:40])[:1500] or rel_path

        symbols.append(
            ParsedSymbol(
                file_path=rel_path,
                name=Path(rel_path).stem,
                qualified_name=rel_path,
                symbol_type="module",
                start_line=1,
                end_line=line_count,
                source_snippet=module_snippet,
                docstring=None,
                is_test=is_test_file,
                language=language,
                imports=module_imports,
                import_bindings=import_bindings,
                exports=exports,
            )
        )

        self._collect_definitions(
            tree.root_node, source_bytes, rel_path, language, symbols, None, rel_path, module_imports, import_bindings
        )

        return ParseResult(
            file_path=rel_path,
            language=language,
            symbols=symbols,
            errors=[],
            module_name=rel_path,
        )

    def _collect_module_imports(
        self,
        node: Node,
        source: bytes,
        imports: list[str],
        bindings: list[tuple[str, str]],
    ) -> None:
        for child in node.children:
            imp, bind = _extract_ts_imports(child, source)
            imports.extend(imp)
            bindings.extend(bind)

    def _collect_definitions(
        self,
        node: Node,
        source: bytes,
        rel_path: str,
        language: str,
        symbols: list[ParsedSymbol],
        class_name: Optional[str],
        module_name: str,
        module_imports: list[str],
        import_bindings: list[tuple[str, str]],
    ) -> None:
        function_types = {
            "function_declaration",
            "function_expression",
            "arrow_function",
            "method_definition",
            "function",
        }
        for child in node.children:
            if child.type in function_types:
                sym = self._parse_function(
                    child, source, rel_path, language, class_name, module_name, module_imports, import_bindings
                )
                if sym:
                    symbols.append(sym)
                body = child.child_by_field_name("body")
                if body:
                    self._collect_definitions(
                        body, source, rel_path, language, symbols, class_name, module_name, module_imports, import_bindings
                    )

            elif child.type in ("class_declaration", "class_expression", "abstract_class_declaration"):
                sym = self._parse_class(
                    child, source, rel_path, language, module_name, module_imports, import_bindings
                )
                if sym:
                    symbols.append(sym)
                body = child.child_by_field_name("body")
                if body:
                    self._collect_definitions(
                        body, source, rel_path, language, symbols, sym.name if sym else class_name, module_name, module_imports, import_bindings
                    )

            elif child.type in ("lexical_declaration", "variable_declaration"):
                # Detect: const foo = () => { ... } or const foo = function() {}
                for decl in child.children:
                    if decl.type == "variable_declarator":
                        val = decl.child_by_field_name("value")
                        if val and val.type in ("arrow_function", "function_expression", "function"):
                            sym = self._parse_function(
                                val, source, rel_path, language, class_name, module_name, module_imports, import_bindings,
                                name_node=decl.child_by_field_name("name"),
                            )
                            if sym:
                                symbols.append(sym)
                            body = val.child_by_field_name("body")
                            if body:
                                self._collect_definitions(
                                    body, source, rel_path, language, symbols, class_name, module_name, module_imports, import_bindings
                                )
            elif child.type == "export_statement":
                for echild in child.children:
                    if echild.type not in ("export", ";", "default"):
                        self._collect_definitions(
                            type("_FP", (), {"children": [echild]})(),
                            source, rel_path, language, symbols, class_name, module_name, module_imports, import_bindings
                        )
            else:
                self._collect_definitions(
                    child, source, rel_path, language, symbols, class_name, module_name, module_imports, import_bindings
                )

    def _parse_function(
        self,
        node: Node,
        source: bytes,
        rel_path: str,
        language: str,
        class_name: Optional[str],
        module_name: str,
        module_imports: list[str],
        import_bindings: list[tuple[str, str]],
        name_node: Optional[Node] = None,
    ) -> Optional[ParsedSymbol]:
        if name_node is None:
            name_node = node.child_by_field_name("name")

        name = _node_text(name_node, source) if name_node else "<anonymous>"
        if name == "<anonymous>":
            return None  # Skip anonymous functions for MVP

        qualified = f"{class_name}.{name}" if class_name else name
        symbol_type = "method" if class_name and node.type == "method_definition" else "function"
        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        snippet = _node_text(node, source)[:2000]
        docstring = _get_js_docstring(node, source)
        calls = _extract_ts_calls(node, source)
        is_test = _is_test_name(name)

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
            language=language,
            calls=calls,
            imports=module_imports,
            import_bindings=import_bindings,
            parent_qualified_name=class_name or module_name,
        )

    def _parse_class(
        self,
        node: Node,
        source: bytes,
        rel_path: str,
        language: str,
        module_name: str,
        module_imports: list[str],
        import_bindings: list[tuple[str, str]],
    ) -> Optional[ParsedSymbol]:
        name_node = node.child_by_field_name("name")
        name = _node_text(name_node, source) if name_node else "<anonymous>"
        if name == "<anonymous>":
            return None

        # Heritage (extends / implements)
        base_classes: list[str] = []
        for child in node.children:
            if child.type == "class_heritage":
                for clause in child.children:
                    if clause.type in ("extends_clause", "implements_clause"):
                        for base in clause.children:
                            if base.type in ("identifier", "type_identifier"):
                                base_classes.append(_node_text(base, source))

        start_line = node.start_point[0] + 1
        end_line = node.end_point[0] + 1
        snippet = _node_text(node, source)[:2000]
        docstring = _get_js_docstring(node, source)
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
            language=language,
            imports=module_imports,
            import_bindings=import_bindings,
            base_classes=base_classes,
            parent_qualified_name=module_name,
        )
