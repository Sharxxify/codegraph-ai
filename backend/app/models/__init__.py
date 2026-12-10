"""SQLAlchemy ORM models for CodeGraph AI."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class Repository(Base):
    """A tracked source-code repository."""

    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "git" | "zip"
    source_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|processing|completed|failed
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    symbol_count: Mapped[int] = mapped_column(Integer, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, default=0)
    languages: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)  # comma-separated
    workspace_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), onupdate=func.now())

    files: Mapped[list["File"]] = relationship("File", back_populates="repository", cascade="all, delete-orphan")
    symbols: Mapped[list["Symbol"]] = relationship("Symbol", back_populates="repository", cascade="all, delete-orphan")
    edges: Mapped[list["GraphEdge"]] = relationship("GraphEdge", back_populates="repository", cascade="all, delete-orphan")
    chunks: Mapped[list["CodeChunk"]] = relationship("CodeChunk", back_populates="repository", cascade="all, delete-orphan")
    indexing_runs: Mapped[list["IndexingRun"]] = relationship("IndexingRun", back_populates="repository", cascade="all, delete-orphan")


class IndexingRun(Base):
    """A single indexing run for a repository."""

    __tablename__ = "indexing_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    files_processed: Mapped[int] = mapped_column(Integer, default=0)
    symbols_extracted: Mapped[int] = mapped_column(Integer, default=0)

    repository: Mapped["Repository"] = relationship("Repository", back_populates="indexing_runs")


class File(Base):
    """A source file within a repository."""

    __tablename__ = "files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)  # relative path within repo
    language: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    line_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    repository: Mapped["Repository"] = relationship("Repository", back_populates="files")
    symbols: Mapped[list["Symbol"]] = relationship("Symbol", back_populates="file", cascade="all, delete-orphan")
    chunks: Mapped[list["CodeChunk"]] = relationship("CodeChunk", back_populates="file", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("repository_id", "file_path", name="uq_file_repo_path"),
        Index("ix_file_repo", "repository_id"),
    )


class Symbol(Base):
    """A code symbol (function, class, method, module, etc.)."""

    __tablename__ = "symbols"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[str] = mapped_column(String(36), ForeignKey("files.id", ondelete="CASCADE"), nullable=False)
    symbol_key: Mapped[str] = mapped_column(Text, nullable=False)  # unique within repo
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    qualified_name: Mapped[str] = mapped_column(Text, nullable=False)
    symbol_type: Mapped[str] = mapped_column(String(50), nullable=False)  # function|class|method|module|import
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, default=1)
    end_line: Mapped[int] = mapped_column(Integer, default=1)
    source_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    docstring: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_test: Mapped[bool] = mapped_column(Boolean, default=False)
    language: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    repository: Mapped["Repository"] = relationship("Repository", back_populates="symbols")
    file: Mapped["File"] = relationship("File", back_populates="symbols")
    chunks: Mapped[list["CodeChunk"]] = relationship("CodeChunk", back_populates="symbol", cascade="all, delete-orphan")
    outgoing_edges: Mapped[list["GraphEdge"]] = relationship("GraphEdge", foreign_keys="GraphEdge.source_symbol_id", back_populates="source_symbol", cascade="all, delete-orphan")
    incoming_edges: Mapped[list["GraphEdge"]] = relationship("GraphEdge", foreign_keys="GraphEdge.target_symbol_id", back_populates="target_symbol", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("repository_id", "symbol_key", name="uq_symbol_key_repo"),
        Index("ix_symbol_repo", "repository_id"),
        Index("ix_symbol_name", "name"),
        Index("ix_symbol_type", "symbol_type"),
    )


class GraphEdge(Base):
    """A directional relationship between two symbols."""

    __tablename__ = "graph_edges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    source_symbol_id: Mapped[str] = mapped_column(String(36), ForeignKey("symbols.id", ondelete="CASCADE"), nullable=False)
    target_symbol_id: Mapped[str] = mapped_column(String(36), ForeignKey("symbols.id", ondelete="CASCADE"), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(50), nullable=False)  # CALLS|IMPORTS|INHERITS|CONTAINS|TESTS|EXPORTS
    source_file: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_line: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    repository: Mapped["Repository"] = relationship("Repository", back_populates="edges")
    source_symbol: Mapped["Symbol"] = relationship("Symbol", foreign_keys=[source_symbol_id], back_populates="outgoing_edges")
    target_symbol: Mapped["Symbol"] = relationship("Symbol", foreign_keys=[target_symbol_id], back_populates="incoming_edges")

    __table_args__ = (
        UniqueConstraint("source_symbol_id", "target_symbol_id", "relationship_type", name="uq_edge"),
        Index("ix_edge_repo", "repository_id"),
        Index("ix_edge_source", "source_symbol_id"),
        Index("ix_edge_target", "target_symbol_id"),
    )


class CodeChunk(Base):
    """A semantic chunk of source code, ready for embedding."""

    __tablename__ = "code_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[str] = mapped_column(String(36), ForeignKey("files.id", ondelete="CASCADE"), nullable=False)
    symbol_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("symbols.id", ondelete="SET NULL"), nullable=True)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, default=1)
    end_line: Mapped[int] = mapped_column(Integer, default=1)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(50), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    embedding: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)  # numpy float32 bytes
    embedding_dim: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now())

    repository: Mapped["Repository"] = relationship("Repository", back_populates="chunks")
    file: Mapped["File"] = relationship("File", back_populates="chunks")
    symbol: Mapped[Optional["Symbol"]] = relationship("Symbol", back_populates="chunks")

    __table_args__ = (
        Index("ix_chunk_repo", "repository_id"),
        Index("ix_chunk_hash", "content_hash"),
    )
