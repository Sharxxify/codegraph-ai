"""Repository CRUD and indexing endpoints."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import safe_relative_path, validate_git_url
from app.db.database import get_db
from app.graph.builder import build_graph_from_db
from app.graph.queries import (
    get_callers,
    get_callees,
    get_imports,
    get_importers,
    get_inheritance_chain,
    get_neighborhood,
    get_related_tests,
)
from app.ingestion.pipeline import create_repository_record, run_full_indexing, run_incremental_indexing
from app.ingestion.zip_extractor import extract_zip
from app.models import File as RepoFile, GraphEdge, IndexingRun, Repository, Symbol
from app.schemas import (
    FileListResponse,
    FileResponse,
    GraphEdgeResponse,
    GraphNodeResponse,
    GraphResponse,
    IndexingStatusResponse,
    RepositoryCreateGit,
    RepositoryListResponse,
    RepositoryResponse,
    SourceSnippetResponse,
    SymbolDetailResponse,
    SymbolListResponse,
    SymbolResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/repositories", tags=["repositories"])


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
def create_git_repository(body: RepositoryCreateGit, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Register a public Git repository and start background indexing."""
    try:
        safe_url = validate_git_url(body.url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    name = body.name or _repo_name_from_url(safe_url)
    repo = create_repository_record(db, name=name, source_type="git", source_url=safe_url)
    background_tasks.add_task(_index_in_background, repo.id)
    return RepositoryResponse.model_validate(repo)


@router.post("/upload", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
async def upload_zip_repository(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Upload a ZIP archive and start background indexing."""
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip files are accepted.")

    # Read and validate size
    content = await file.read()
    if len(content) > settings.max_repo_size_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"ZIP file exceeds {settings.max_repo_size_mb}MB limit.",
        )

    # Create repository record
    name = file.filename.removesuffix(".zip")
    repo = create_repository_record(db, name=name, source_type="zip")

    # Write ZIP to workspace
    workspace = settings.workspace_path / repo.id
    workspace.mkdir(parents=True, exist_ok=True)
    zip_path = workspace.parent / f"{repo.id}.zip"
    zip_path.write_bytes(content)

    # Extract (safe)
    try:
        extract_zip(zip_path, workspace)
    except (ValueError, RuntimeError) as exc:
        from app.ingestion.pipeline import _update_repo_status
        _update_repo_status(db, repo.id, "failed", str(exc))
        zip_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        zip_path.unlink(missing_ok=True)

    background_tasks.add_task(_index_in_background, repo.id)
    return RepositoryResponse.model_validate(repo)


@router.get("", response_model=RepositoryListResponse)
def list_repositories(db: Session = Depends(get_db)):
    """List all repositories."""
    repos = db.query(Repository).order_by(Repository.created_at.desc()).all()
    return RepositoryListResponse(
        items=[RepositoryResponse.model_validate(r) for r in repos],
        total=len(repos),
    )


@router.get("/{repo_id}", response_model=RepositoryResponse)
def get_repository(repo_id: str, db: Session = Depends(get_db)):
    """Get a single repository by ID."""
    repo = _get_repo_or_404(repo_id, db)
    return RepositoryResponse.model_validate(repo)


@router.post("/{repo_id}/index", status_code=status.HTTP_202_ACCEPTED)
def reindex_repository(
    repo_id: str,
    background_tasks: BackgroundTasks,
    mode: str = Query(default="incremental", pattern="^(incremental|full)$"),
    db: Session = Depends(get_db),
):
    """Trigger incremental (default) or full re-indexing of a repository."""
    repo = _get_repo_or_404(repo_id, db)
    if repo.status == "processing":
        raise HTTPException(status_code=409, detail="Indexing already in progress.")
    background_tasks.add_task(_index_in_background, repo_id, mode)
    return {"message": f"{mode.capitalize()} indexing started", "repository_id": repo_id, "mode": mode}


@router.get("/{repo_id}/status", response_model=IndexingStatusResponse)
def get_indexing_status(repo_id: str, db: Session = Depends(get_db)):
    """Get indexing status for a repository."""
    repo = _get_repo_or_404(repo_id, db)
    latest_run = (
        db.query(IndexingRun)
        .filter(IndexingRun.repository_id == repo_id)
        .order_by(IndexingRun.started_at.desc())
        .first()
    )
    return IndexingStatusResponse(
        repository_id=repo_id,
        status=repo.status,
        file_count=repo.file_count,
        symbol_count=repo.symbol_count,
        edge_count=repo.edge_count,
        error_message=repo.error_message,
        latest_run={
            "id": latest_run.id,
            "status": latest_run.status,
            "started_at": latest_run.started_at.isoformat() if latest_run.started_at else None,
            "completed_at": latest_run.completed_at.isoformat() if latest_run.completed_at else None,
            "files_processed": latest_run.files_processed,
            "symbols_extracted": latest_run.symbols_extracted,
            "error_message": latest_run.error_message,
        } if latest_run else None,
    )


@router.get("/{repo_id}/graph", response_model=GraphResponse)
def get_graph(
    repo_id: str,
    center_symbol_id: Optional[str] = None,
    depth: int = Query(default=1, ge=1, le=3),
    symbol_types: Optional[str] = None,
    relationship_types: Optional[str] = None,
    search: Optional[str] = None,
    max_nodes: int = Query(default=150, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """
    Return a filtered or neighborhood-focused code graph for visualization.

    Supports neighborhood expansion (center_symbol_id + depth), node type filters,
    relationship type filters, symbol name search, and node-count bounding.
    """
    _get_repo_or_404(repo_id, db)

    G = build_graph_from_db(repo_id, db)
    allowed_sym_types = (
        {t.strip().lower() for t in symbol_types.split(",") if t.strip()}
        if symbol_types
        else None
    )
    allowed_rel_types = (
        {t.strip().upper() for t in relationship_types.split(",") if t.strip()}
        if relationship_types
        else None
    )

    if center_symbol_id:
        if center_symbol_id not in G:
            raise HTTPException(status_code=404, detail=f"Symbol '{center_symbol_id}' not found in graph.")
        nb = get_neighborhood(G, center_symbol_id, depth=depth)
        candidate_ids = [n["id"] for n in nb["nodes"]]
    elif search:
        term = search.lower().strip()
        matched_ids = [
            nid for nid, attrs in G.nodes(data=True)
            if term in attrs.get("name", "").lower() or term in attrs.get("qualified_name", "").lower()
        ]
        # Expand 1 hop around top matches so the graph displays connections
        expanded: set[str] = set(matched_ids[:20])
        for nid in matched_ids[:10]:
            expanded.update(G.predecessors(nid))
            expanded.update(G.successors(nid))
        candidate_ids = list(expanded)
    else:
        # Prioritize connected nodes over isolates when sampling large graphs
        ordered = sorted(
            G.nodes(),
            key=lambda nid: (G.in_degree(nid) + G.out_degree(nid)),
            reverse=True,
        )
        candidate_ids = ordered

    # Apply symbol_type filter (always keeping center_symbol_id if provided)
    filtered_ids: list[str] = []
    for nid in candidate_ids:
        attrs = G.nodes[nid]
        if allowed_sym_types and nid != center_symbol_id:
            if attrs.get("symbol_type", "").lower() not in allowed_sym_types:
                continue
        filtered_ids.append(nid)
        if len(filtered_ids) >= max_nodes:
            break

    node_id_set = set(filtered_ids)

    # Read exact individual edges from DB so multi-type pairs (e.g. CONTAINS + EXPORTS) are preserved
    db_edges = []
    if node_id_set:
        edge_query = db.query(GraphEdge).filter(
            GraphEdge.repository_id == repo_id,
            GraphEdge.source_symbol_id.in_(node_id_set),
            GraphEdge.target_symbol_id.in_(node_id_set),
        )
        if allowed_rel_types:
            edge_query = edge_query.filter(GraphEdge.relationship_type.in_(allowed_rel_types))
        db_edges = edge_query.all()
    total_db_edges = db.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).count()

    return GraphResponse(
        nodes=[
            GraphNodeResponse(
                id=nid,
                name=G.nodes[nid].get("name", "?"),
                qualified_name=G.nodes[nid].get("qualified_name") or G.nodes[nid].get("name", "?"),
                symbol_type=G.nodes[nid].get("symbol_type", "unknown"),
                file_path=G.nodes[nid].get("file_path", ""),
                start_line=G.nodes[nid].get("start_line", 1),
                end_line=G.nodes[nid].get("end_line", 1),
                is_test=G.nodes[nid].get("is_test", False),
                language=G.nodes[nid].get("language", ""),
            )
            for nid in filtered_ids
        ],
        edges=[
            GraphEdgeResponse(
                source=e.source_symbol_id,
                target=e.target_symbol_id,
                relationship_type=e.relationship_type,
                confidence=e.confidence,
            )
            for e in db_edges
        ],
        total_nodes=G.number_of_nodes(),
        total_edges=total_db_edges,
    )


@router.get("/{repo_id}/symbols", response_model=SymbolListResponse)
def list_symbols(
    repo_id: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    symbol_type: Optional[str] = None,
    file_path: Optional[str] = None,
    search: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """List symbols in a repository with optional filters and pagination."""
    _get_repo_or_404(repo_id, db)
    q = db.query(Symbol).filter(Symbol.repository_id == repo_id)
    if symbol_type:
        q = q.filter(Symbol.symbol_type == symbol_type)
    if file_path:
        q = q.filter(Symbol.file_path == file_path)
    if search:
        pattern = f"%{search}%"
        q = q.filter(Symbol.qualified_name.ilike(pattern) | Symbol.name.ilike(pattern))
    total = q.count()
    items = q.order_by(Symbol.file_path, Symbol.start_line).offset((page - 1) * page_size).limit(page_size).all()
    return SymbolListResponse(
        items=[SymbolResponse.model_validate(s) for s in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{repo_id}/symbols/{symbol_id}", response_model=SymbolDetailResponse)
def get_symbol_detail(repo_id: str, symbol_id: str, db: Session = Depends(get_db)):
    """Get detailed metadata, source snippet, and direct graph neighbors for a symbol."""
    _get_repo_or_404(repo_id, db)
    sym = db.query(Symbol).filter(Symbol.id == symbol_id, Symbol.repository_id == repo_id).first()
    if not sym:
        raise HTTPException(status_code=404, detail=f"Symbol '{symbol_id}' not found in repository.")

    G = build_graph_from_db(repo_id, db)
    return SymbolDetailResponse(
        id=sym.id,
        name=sym.name,
        qualified_name=sym.qualified_name,
        symbol_type=sym.symbol_type,
        file_path=sym.file_path,
        start_line=sym.start_line,
        end_line=sym.end_line,
        language=sym.language,
        is_test=sym.is_test,
        docstring=sym.docstring,
        source_snippet=sym.source_snippet,
        callers=get_callers(G, sym.id),
        callees=get_callees(G, sym.id),
        imports=get_imports(G, sym.id),
        importers=get_importers(G, sym.id),
        related_tests=get_related_tests(G, sym.id),
        inheritance=get_inheritance_chain(G, sym.id),
    )


@router.get("/{repo_id}/files", response_model=FileListResponse)
def list_files(repo_id: str, db: Session = Depends(get_db)):
    """List indexed source files in a repository."""
    _get_repo_or_404(repo_id, db)
    files = (
        db.query(RepoFile)
        .filter(RepoFile.repository_id == repo_id)
        .order_by(RepoFile.file_path)
        .all()
    )
    return FileListResponse(
        items=[FileResponse.model_validate(f) for f in files],
        total=len(files),
    )


@router.get("/{repo_id}/source", response_model=SourceSnippetResponse)
def read_indexed_source(
    repo_id: str,
    file_path: str = Query(..., min_length=1),
    start_line: int = Query(default=1, ge=1),
    end_line: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
):
    """
    Safely read source lines for an indexed file inside the repository's workspace.

    Restricts reads exclusively to files indexed for ``repo_id`` inside its workspace.
    """
    repo = _get_repo_or_404(repo_id, db)
    file_rec = (
        db.query(RepoFile)
        .filter(RepoFile.repository_id == repo_id, RepoFile.file_path == file_path)
        .first()
    )
    if not file_rec:
        raise HTTPException(status_code=404, detail=f"Indexed file '{file_path}' not found in repository.")

    if not repo.workspace_path:
        raise HTTPException(status_code=404, detail="Repository workspace is not available on disk.")

    workspace = Path(repo.workspace_path).resolve()
    target = (workspace / file_path).resolve()
    try:
        safe_relative_path(workspace, target)
    except ValueError:
        raise HTTPException(status_code=403, detail="Access outside repository workspace is forbidden.")

    if not target.is_file():
        raise HTTPException(status_code=404, detail="Source file missing from workspace.")

    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    total_lines = len(lines)
    eff_end = min(total_lines, end_line if end_line is not None else min(total_lines, start_line + 199))
    if end_line is not None and end_line < start_line:
        eff_end = start_line
    # Bound response slice to 400 lines max
    eff_end = min(eff_end, start_line + 399, total_lines)
    selected = lines[start_line - 1:eff_end]

    return SourceSnippetResponse(
        file_path=file_rec.file_path,
        language=file_rec.language,
        start_line=start_line,
        end_line=max(start_line, eff_end),
        total_lines=total_lines,
        content="\n".join(selected),
    )


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(repo_id: str, db: Session = Depends(get_db)):
    """Delete a repository and all its data."""
    repo = _get_repo_or_404(repo_id, db)
    # Cleanup workspace
    if repo.workspace_path:
        import shutil
        shutil.rmtree(repo.workspace_path, ignore_errors=True)
    db.delete(repo)
    db.commit()


# ── Helpers ──────────────────────────────────────────────────────────────────

def _get_repo_or_404(repo_id: str, db: Session) -> Repository:
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found.")
    return repo


def _repo_name_from_url(url: str) -> str:
    """Extract a display name from a Git URL."""
    name = url.rstrip("/").split("/")[-1]
    return name.removesuffix(".git") or "repository"


def _index_in_background(repo_id: str, mode: str = "full") -> None:
    """Run full or incremental indexing pipeline in a background task with its own DB session."""
    from app.db.database import SessionLocal
    db = SessionLocal()
    try:
        if mode == "incremental":
            run_incremental_indexing(repo_id, db)
        else:
            run_full_indexing(repo_id, db)
    except Exception as exc:
        logger.error("Background indexing error for %s (%s): %s", repo_id, mode, exc)
    finally:
        db.close()
