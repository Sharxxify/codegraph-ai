"""Semantic code chunking: symbol-aware chunking for embedding."""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass

from app.ingestion.parsers.base_parser import ParsedSymbol

logger = logging.getLogger(__name__)

# Maximum chunk character length (before truncation)
MAX_CHUNK_CHARS = 4000


@dataclass
class CodeChunkData:
    """A chunk ready for embedding."""
    file_path: str
    start_line: int
    end_line: int
    source_text: str
    language: str
    content_hash: str
    symbol_qualified_name: str | None = None  # for linking back to a symbol


def make_chunk_text(symbol: ParsedSymbol) -> str:
    """
    Build the text representation of a symbol for embedding.

    Includes context: file path, symbol type, name, and source snippet.
    This gives the embedding model useful structural context.
    """
    parts = [
        f"# File: {symbol.file_path}",
        f"# {symbol.symbol_type}: {symbol.qualified_name}",
        f"# Language: {symbol.language}",
        f"# Lines: {symbol.start_line}-{symbol.end_line}",
    ]
    if symbol.docstring:
        parts.append(f"# Docstring: {symbol.docstring[:200]}")
    parts.append(symbol.source_snippet[:MAX_CHUNK_CHARS])
    return "\n".join(parts)


def chunk_symbols(symbols: list[ParsedSymbol]) -> list[CodeChunkData]:
    """
    Create one embedding chunk per symbol (function/class/method).

    This is symbol-aware chunking: we do NOT split functions across multiple
    chunks, and we do NOT include arbitrary fixed-size windows that cut across
    symbol boundaries. Small symbols may be grouped in a future optimization.
    """
    chunks: list[CodeChunkData] = []
    for sym in symbols:
        text = make_chunk_text(sym)
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
        chunks.append(
            CodeChunkData(
                file_path=sym.file_path,
                start_line=sym.start_line,
                end_line=sym.end_line,
                source_text=text,
                language=sym.language,
                content_hash=content_hash,
                symbol_qualified_name=sym.qualified_name,
            )
        )
    return chunks
