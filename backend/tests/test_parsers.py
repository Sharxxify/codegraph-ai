"""Unit tests for Python and TypeScript parsers."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from tests.fixtures.sample_code import PYTHON_FIXTURE, TYPESCRIPT_FIXTURE
from app.ingestion.parsers.python_parser import PythonParser
from app.ingestion.parsers.typescript_parser import TypeScriptParser


def write_temp_file(content: str, suffix: str, tmp_path: Path) -> tuple[Path, Path]:
    """Write content to a temp file and return (file_path, repo_root)."""
    src = tmp_path / f"test_file{suffix}"
    src.write_text(content, encoding="utf-8")
    return src, tmp_path


class TestPythonParser:
    """Tests for the Tree-sitter Python parser."""

    def setup_method(self):
        self.parser = PythonParser()

    def test_supported_languages(self):
        assert "python" in self.parser.supported_languages

    def test_parses_functions(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        assert result.language == "python"
        names = [s.name for s in result.symbols]
        assert "calculate_price" in names
        assert "apply_tax" in names

    def test_parses_classes(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        class_symbols = [s for s in result.symbols if s.symbol_type == "class"]
        class_names = [s.name for s in class_symbols]
        assert "Order" in class_names
        assert "DiscountedOrder" in class_names

    def test_parses_methods(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        methods = [s for s in result.symbols if s.symbol_type == "method"]
        method_names = [s.name for s in methods]
        assert "add_item" in method_names
        assert "total" in method_names

    def test_qualified_name_for_methods(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        qnames = [s.qualified_name for s in result.symbols]
        assert "Order.add_item" in qnames
        assert "Order.total" in qnames

    def test_detects_test_functions(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        test_syms = [s for s in result.symbols if s.is_test]
        assert len(test_syms) >= 2
        test_names = [s.name for s in test_syms]
        assert "test_calculate_price_basic" in test_names

    def test_extracts_base_classes(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        discounted = next(
            (s for s in result.symbols if s.name == "DiscountedOrder"), None
        )
        assert discounted is not None
        assert "Order" in discounted.base_classes

    def test_line_numbers_one_based(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        for sym in result.symbols:
            assert sym.start_line >= 1, f"{sym.name} has start_line < 1"
            assert sym.end_line >= sym.start_line, f"{sym.name} has end_line < start_line"

    def test_source_snippet_present(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        for sym in result.symbols:
            assert sym.source_snippet, f"{sym.name} has empty source_snippet"

    def test_symbol_key_unique(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        keys = [s.symbol_key("test-repo") for s in result.symbols]
        assert len(keys) == len(set(keys)), "Duplicate symbol keys detected"

    def test_nonexistent_file(self, tmp_path):
        result = self.parser.parse_file(tmp_path / "missing.py", tmp_path)
        assert len(result.errors) > 0

    def test_extracts_calls(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        # total_with_tax should call apply_tax
        total_with_tax = next(
            (s for s in result.symbols if s.name == "total_with_tax"), None
        )
        assert total_with_tax is not None
        assert "apply_tax" in total_with_tax.calls

    def test_decorated_function_not_duplicated(self, tmp_path):
        code = (
            "def dec(fn):\n    return fn\n\n"
            "@dec\ndef greet():\n    return 'hi'\n"
        )
        src, root = write_temp_file(code, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        greets = [s for s in result.symbols if s.name == "greet"]
        assert len(greets) == 1
        assert "@dec" in greets[0].decorators

    def test_emits_module_symbol_with_imports(self, tmp_path):
        src, root = write_temp_file(PYTHON_FIXTURE, ".py", tmp_path)
        result = self.parser.parse_file(src, root)
        mods = [s for s in result.symbols if s.symbol_type == "module"]
        assert len(mods) == 1
        assert "os" in mods[0].imports
        assert "pathlib" in mods[0].imports


class TestTypeScriptParser:
    """Tests for the Tree-sitter TypeScript parser."""

    def setup_method(self):
        self.parser = TypeScriptParser()

    def test_supported_languages(self):
        assert "typescript" in self.parser.supported_languages
        assert "javascript" in self.parser.supported_languages

    def test_parses_functions(self, tmp_path):
        src, root = write_temp_file(TYPESCRIPT_FIXTURE, ".ts", tmp_path)
        result = self.parser.parse_file(src, root)
        names = [s.name for s in result.symbols]
        assert "calculateTotal" in names

    def test_parses_classes(self, tmp_path):
        src, root = write_temp_file(TYPESCRIPT_FIXTURE, ".ts", tmp_path)
        result = self.parser.parse_file(src, root)
        class_names = [s.name for s in result.symbols if s.symbol_type == "class"]
        assert "ShoppingCart" in class_names

    def test_parses_inheritance(self, tmp_path):
        src, root = write_temp_file(TYPESCRIPT_FIXTURE, ".ts", tmp_path)
        result = self.parser.parse_file(src, root)
        discount_cart = next(
            (s for s in result.symbols if s.name == "DiscountCart"), None
        )
        assert discount_cart is not None
        assert "ShoppingCart" in discount_cart.base_classes

    def test_line_numbers_one_based(self, tmp_path):
        src, root = write_temp_file(TYPESCRIPT_FIXTURE, ".ts", tmp_path)
        result = self.parser.parse_file(src, root)
        for sym in result.symbols:
            assert sym.start_line >= 1

    def test_no_errors_on_valid_file(self, tmp_path):
        src, root = write_temp_file(TYPESCRIPT_FIXTURE, ".ts", tmp_path)
        result = self.parser.parse_file(src, root)
        assert result.errors == []
