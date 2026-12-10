"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field, HttpUrl


# ── Repository schemas ──────────────────────────────────────────────────────

class RepositoryCreateGit(BaseModel):
    url: str = Field(..., description="Public Git repository URL")
    name: Optional[str] = Field(None, description="Display name (defaults to repo name from URL)")


class RepositoryResponse(BaseModel):
    id: str
    name: str
    source_type: str
    source_url: Optional[str]
    status: str
    error_message: Optional[str]
    file_count: int
    symbol_count: int
    edge_count: int
    languages: Optional[str]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class RepositoryListResponse(BaseModel):
    items: list[RepositoryResponse]
    total: int


class IndexingStatusResponse(BaseModel):
    repository_id: str
    status: str
    file_count: int
    symbol_count: int
    edge_count: int
    error_message: Optional[str]
    latest_run: Optional[dict]


# ── Symbol schemas ──────────────────────────────────────────────────────────

class SymbolResponse(BaseModel):
    id: str
    name: str
    qualified_name: str
    symbol_type: str
    file_path: str
    start_line: int
    end_line: int
    language: str
    is_test: bool
    docstring: Optional[str]

    model_config = {"from_attributes": True}


class SymbolDetailResponse(SymbolResponse):
    source_snippet: Optional[str] = None
    callers: list[dict] = Field(default_factory=list)
    callees: list[dict] = Field(default_factory=list)
    imports: list[dict] = Field(default_factory=list)
    importers: list[dict] = Field(default_factory=list)
    related_tests: list[dict] = Field(default_factory=list)
    inheritance: list[dict] = Field(default_factory=list)


class SymbolListResponse(BaseModel):
    items: list[SymbolResponse]
    total: int
    page: int
    page_size: int


class FileResponse(BaseModel):
    id: str
    file_path: str
    language: Optional[str]
    size_bytes: int
    line_count: int

    model_config = {"from_attributes": True}


class FileListResponse(BaseModel):
    items: list[FileResponse]
    total: int


class SourceSnippetResponse(BaseModel):
    file_path: str
    language: Optional[str]
    start_line: int
    end_line: int
    total_lines: int
    content: str


# ── Graph schemas ───────────────────────────────────────────────────────────

class GraphNodeResponse(BaseModel):
    id: str
    name: str
    qualified_name: str
    symbol_type: str
    file_path: str
    start_line: int
    end_line: int
    is_test: bool = False
    language: str = ""


class GraphEdgeResponse(BaseModel):
    source: str  # node ID
    target: str  # node ID
    relationship_type: str
    confidence: float = 1.0


class GraphResponse(BaseModel):
    nodes: list[GraphNodeResponse]
    edges: list[GraphEdgeResponse]
    total_nodes: int
    total_edges: int


# ── Search schemas ──────────────────────────────────────────────────────────

class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    language: Optional[str] = None
    top_k: int = Field(default=10, ge=1, le=50)


class SearchResultResponse(BaseModel):
    chunk_id: str
    symbol_id: Optional[str]
    file_path: str
    start_line: int
    end_line: int
    source_text: str
    language: str
    score: float
    match_type: str


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResultResponse]
    total: int


# ── Ask schemas ─────────────────────────────────────────────────────────────

class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=8, ge=1, le=20)


class EvidenceBlock(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    source_text: str
    score: float
    chunk_id: str
    symbol_id: Optional[str]


class AskResponseSchema(BaseModel):
    question: str
    answer: str
    evidence: list[EvidenceBlock]
    graph_context: list[dict]
    symbol_ids: list[str]
    citations: list[dict] = Field(default_factory=list)
    retrieval_metadata: dict


# ── Impact schemas ──────────────────────────────────────────────────────────

class ImpactRequest(BaseModel):
    symbol_id: Optional[str] = None
    file_path: Optional[str] = None
    max_depth: int = Field(default=4, ge=1, le=8)
    include_llm_summary: bool = True


class ImpactNodeResponse(BaseModel):
    symbol_id: str
    name: str
    qualified_name: str
    file_path: str
    start_line: int
    end_line: int
    symbol_type: str
    relationship_path: list[str]
    depth: int
    is_direct: bool
    is_test: bool


class ImpactResponse(BaseModel):
    target_symbol_id: str
    target_name: str
    direct_dependents: list[ImpactNodeResponse]
    transitive_dependents: list[ImpactNodeResponse]
    related_tests: list[dict]
    dependency_paths: list[list[str]]
    dependency_path_nodes: list[list[dict]] = Field(default_factory=list)
    total_affected: int
    cycles_detected: bool
    llm_summary: Optional[str] = None


# ── Insights schemas ────────────────────────────────────────────────────────

class InsightsResponse(BaseModel):
    circular_dependencies: list[list[str]]
    circular_module_dependencies: list[list[dict]] = Field(default_factory=list)
    highly_connected: list[dict]
    isolated_nodes: list[dict]
    dependency_clusters: list[dict] = Field(default_factory=list)
    total_nodes: int
    total_edges: int
    coupling_summary: str
    metrics_explanation: dict[str, str] = Field(default_factory=dict)


# ── Health schemas ──────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    status: str
    database: str
    ollama: str
    ollama_model: str
    embedding_model: str = ""
    embedding_available: bool = False
    version: str = "0.1.0"
