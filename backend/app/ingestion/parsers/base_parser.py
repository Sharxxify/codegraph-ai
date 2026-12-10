"""Abstract base class for Tree-sitter parsers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class ParsedSymbol:
    """A code symbol extracted by static analysis."""

    # Identity
    file_path: str           # relative POSIX path
    name: str                # bare name (e.g. "calculate_price")
    qualified_name: str      # qualified (e.g. "Order.calculate_price")
    symbol_type: str         # function|class|method|module|import

    # Source location (1-based line numbers)
    start_line: int
    end_line: int

    # Content
    source_snippet: str      # raw source text of the symbol
    docstring: Optional[str] = None

    # Flags
    is_test: bool = False
    language: str = "unknown"

    # Relationships extracted at parse time
    calls: list[str] = field(default_factory=list)            # function/method names called
    imports: list[str] = field(default_factory=list)          # imported module/path strings
    import_bindings: list[tuple[str, str]] = field(default_factory=list)  # (module_spec, imported_name)
    exports: list[str] = field(default_factory=list)          # exported symbol names
    base_classes: list[str] = field(default_factory=list)     # for class INHERITS edges
    decorators: list[str] = field(default_factory=list)
    parent_qualified_name: Optional[str] = None               # enclosing class or module qualified name

    def symbol_key(self, repo_id: str) -> str:
        """Globally unique symbol identifier."""
        return f"{repo_id}::{self.file_path}::{self.symbol_type}::{self.qualified_name}"


@dataclass
class ParseResult:
    """Result of parsing a single source file."""

    file_path: str
    language: str
    symbols: list[ParsedSymbol]
    errors: list[str] = field(default_factory=list)
    module_name: Optional[str] = None


class BaseParser(ABC):
    """Abstract parser interface."""

    @abstractmethod
    def parse_file(self, file_path: Path, repo_root: Path) -> ParseResult:
        """Parse a source file and return extracted symbols."""
        ...

    @property
    @abstractmethod
    def supported_languages(self) -> list[str]:
        """Languages this parser handles."""
        ...
