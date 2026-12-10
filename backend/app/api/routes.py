"""Search, Ask, Impact, and Insights API endpoints."""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db
from app.impact.analyzer import analyze_file_impact, analyze_impact
from app.llm.client import OllamaClient, get_ollama_client
from app.llm.orchestrator import ask_question
from app.llm.prompts import IMPACT_SYSTEM_PROMPT, build_impact_prompt
from app.models import Repository, Symbol
from app.retrieval.embedder import is_embedding_model_available
from app.retrieval.search import hybrid_search, symbol_name_search
from app.schemas import (
    AskRequest,
    AskResponseSchema,
    EvidenceBlock,
    HealthResponse,
    ImpactNodeResponse,
    ImpactRequest,
    ImpactResponse,
    InsightsResponse,
    SearchRequest,
    SearchResponse,
    SearchResultResponse,
)

logger = logging.getLogger(__name__)

search_router = APIRouter(prefix="/api/repositories", tags=["search"])
ask_router = APIRouter(prefix="/api/repositories", tags=["ask"])
impact_router = APIRouter(prefix="/api/repositories", tags=["impact"])
insights_router = APIRouter(prefix="/api/repositories", tags=["insights"])


# ── Search ────────────────────────────────────────────────────────────────────

@search_router.post("/{repo_id}/search", response_model=SearchResponse)
def search_code(repo_id: str, body: SearchRequest, db: Session = Depends(get_db)):
    """Hybrid semantic + lexical code search."""
    _require_completed(repo_id, db)
    results = hybrid_search(
        query=body.query,
        repo_id=repo_id,
        db=db,
        top_k=body.top_k,
        language=body.language,
    )
    return SearchResponse(
        query=body.query,
        results=[
            SearchResultResponse(
                chunk_id=r.chunk_id,
                symbol_id=r.symbol_id,
                file_path=r.file_path,
                start_line=r.start_line,
                end_line=r.end_line,
                source_text=r.source_text[:500],  # truncate for response
                language=r.language,
                score=round(r.score, 4),
                match_type=r.match_type,
            )
            for r in results
        ],
        total=len(results),
    )


# ── Ask ───────────────────────────────────────────────────────────────────────

@ask_router.post("/{repo_id}/ask", response_model=AskResponseSchema)
def ask_about_code(
    repo_id: str,
    body: AskRequest,
    db: Session = Depends(get_db),
    ollama: OllamaClient = Depends(get_ollama_client),
):
    """Ask a natural-language question about the codebase using GraphRAG."""
    _require_completed(repo_id, db)

    response = ask_question(
        question=body.question,
        repo_id=repo_id,
        db=db,
        ollama_client=ollama,
        top_k=body.top_k,
    )

    return AskResponseSchema(
        question=body.question,
        answer=response.answer,
        evidence=[EvidenceBlock(**ev) for ev in response.evidence],
        graph_context=response.graph_context,
        symbol_ids=response.symbol_ids,
        citations=response.citations,
        retrieval_metadata=response.retrieval_metadata,
    )


# ── Impact ────────────────────────────────────────────────────────────────────

def _build_impact_response(report, include_llm_summary: bool, ollama: OllamaClient) -> ImpactResponse:
    llm_summary: Optional[str] = None
    if include_llm_summary and ollama.is_available():
        try:
            prompt = build_impact_prompt(
                symbol_name=report.target_name,
                direct_dependents=[
                    {
                        "source": {
                            "qualified_name": n.qualified_name,
                            "file_path": n.file_path,
                            "start_line": n.start_line,
                        }
                    }
                    for n in report.direct_dependents
                ],
                transitive_dependents=[
                    {"qualified_name": n.qualified_name, "file_path": n.file_path}
                    for n in report.transitive_dependents
                ],
                related_tests=report.related_tests,
            )
            llm_summary = ollama.generate(prompt=prompt, system_prompt=IMPACT_SYSTEM_PROMPT)
        except Exception as exc:
            logger.warning("LLM impact summary failed: %s", exc)
            llm_summary = f"LLM summary unavailable: {exc}"

    return ImpactResponse(
        target_symbol_id=report.target_symbol_id,
        target_name=report.target_name,
        direct_dependents=[ImpactNodeResponse(**n.__dict__) for n in report.direct_dependents],
        transitive_dependents=[ImpactNodeResponse(**n.__dict__) for n in report.transitive_dependents],
        related_tests=report.related_tests,
        dependency_paths=report.dependency_paths,
        dependency_path_nodes=report.dependency_path_nodes,
        total_affected=report.total_affected,
        cycles_detected=report.cycles_detected,
        llm_summary=llm_summary,
    )


@impact_router.get("/{repo_id}/impact/{symbol_id}", response_model=ImpactResponse)
def get_impact_analysis(
    repo_id: str,
    symbol_id: str,
    max_depth: int = 4,
    include_llm_summary: bool = True,
    db: Session = Depends(get_db),
    ollama: OllamaClient = Depends(get_ollama_client),
):
    """Analyze the potential impact of changing a symbol."""
    _require_completed(repo_id, db)

    sym = db.query(Symbol).filter(Symbol.id == symbol_id, Symbol.repository_id == repo_id).first()
    if not sym:
        raise HTTPException(status_code=404, detail=f"Symbol '{symbol_id}' not found in repository.")

    report = analyze_impact(repo_id, symbol_id, db, max_depth=max_depth)
    return _build_impact_response(report, include_llm_summary, ollama)


@impact_router.post("/{repo_id}/impact", response_model=ImpactResponse)
def analyze_target_impact(
    repo_id: str,
    body: ImpactRequest,
    db: Session = Depends(get_db),
    ollama: OllamaClient = Depends(get_ollama_client),
):
    """Analyze the potential impact of changing either a symbol_id or a file_path."""
    _require_completed(repo_id, db)

    if not body.symbol_id and not body.file_path:
        raise HTTPException(status_code=422, detail="Either symbol_id or file_path must be provided.")

    if body.symbol_id:
        sym = db.query(Symbol).filter(Symbol.id == body.symbol_id, Symbol.repository_id == repo_id).first()
        if not sym:
            raise HTTPException(status_code=404, detail=f"Symbol '{body.symbol_id}' not found in repository.")
        report = analyze_impact(repo_id, body.symbol_id, db, max_depth=body.max_depth)
    else:
        exists = db.query(Symbol).filter(Symbol.repository_id == repo_id, Symbol.file_path == body.file_path).first()
        if not exists:
            raise HTTPException(status_code=404, detail=f"No indexed symbols found for file '{body.file_path}'.")
        report = analyze_file_impact(repo_id, body.file_path, db, max_depth=body.max_depth)

    return _build_impact_response(report, body.include_llm_summary, ollama)


# ── Insights ──────────────────────────────────────────────────────────────────

@insights_router.get("/{repo_id}/insights", response_model=InsightsResponse)
def get_architecture_insights(repo_id: str, db: Session = Depends(get_db)):
    """Return architecture insights: circular deps, coupling metrics, clusters, isolated nodes."""
    _require_completed(repo_id, db)

    from app.graph.builder import build_graph_from_db
    from app.graph.queries import (
        detect_circular_dependencies,
        detect_circular_module_dependencies,
        get_dependency_clusters,
        get_highly_connected_nodes,
        get_isolated_nodes,
    )

    G = build_graph_from_db(repo_id, db)
    cycles = detect_circular_dependencies(G)
    module_cycles = detect_circular_module_dependencies(G)
    highly_connected = get_highly_connected_nodes(G, top_n=10)
    isolated = get_isolated_nodes(G)
    clusters = get_dependency_clusters(G, min_size=2, top_n=10)

    n = G.number_of_nodes()
    e = G.number_of_edges()
    avg_degree = (2 * e / n) if n > 0 else 0

    coupling_summary = (
        f"Repository graph has {n} nodes and {e} edges. "
        f"Average degree: {avg_degree:.1f}. "
        f"Module import cycles: {len(module_cycles)}. "
        f"Total graph cycles: {len(cycles)}. "
        f"Isolated symbols: {len(isolated)}. "
        "Note: Coupling metrics reflect statically detected references only and do not imply defects."
    )

    metrics_explanation = {
        "circular_module_dependencies": "Directed cycles detected among module nodes over static IMPORTS edges using Tarjan/simple-cycles traversal.",
        "highly_connected": "Symbols ranked by total degree (in_degree + out_degree) across CALLS, IMPORTS, INHERITS, CONTAINS, EXPORTS, and TESTS edges.",
        "isolated_nodes": "Symbols with zero incoming and zero outgoing statically resolved edges (common for entrypoints, callbacks, or dynamic dispatch targets).",
        "dependency_clusters": "Weakly connected components of size >= 2 in the static dependency graph.",
    }

    return InsightsResponse(
        circular_dependencies=cycles[:20],
        circular_module_dependencies=module_cycles[:20],
        highly_connected=highly_connected,
        isolated_nodes=isolated[:50],
        dependency_clusters=clusters,
        total_nodes=n,
        total_edges=e,
        coupling_summary=coupling_summary,
        metrics_explanation=metrics_explanation,
    )


# ── Health ────────────────────────────────────────────────────────────────────

health_router = APIRouter(tags=["health"])


@health_router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db), ollama: OllamaClient = Depends(get_ollama_client)):
    """Health check endpoint."""
    db_ok = "ok"
    try:
        db.execute(__import__("sqlalchemy").text("SELECT 1"))
    except Exception as exc:
        db_ok = f"error: {exc}"

    ollama_ok = "ok" if ollama.is_available() else "unavailable"
    embed_ok = is_embedding_model_available()

    return HealthResponse(
        status="ok" if db_ok == "ok" else "degraded",
        database=db_ok,
        ollama=ollama_ok,
        ollama_model=ollama.model,
        embedding_model=settings.embedding_model,
        embedding_available=embed_ok,
        version="0.1.0",
    )


# ── Helpers ───────────────────────────────────────────────────────────────────

def _require_completed(repo_id: str, db: Session) -> Repository:
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found.")
    if repo.status == "processing":
        raise HTTPException(status_code=409, detail="Repository is still being indexed.")
    if repo.status == "failed":
        raise HTTPException(
            status_code=422,
            detail=f"Repository indexing failed: {repo.error_message}. Please re-index.",
        )
    if repo.status == "pending":
        raise HTTPException(status_code=409, detail="Repository indexing has not started yet.")
    return repo
