"""Repository ingestion pipeline: orchestrates clone/extract, parse, graph build, embed."""
from __future__ import annotations

import hashlib
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.graph.builder import add_edges_from_symbols
from app.ingestion.file_filter import SourceFile, content_hash, iter_source_files
from app.ingestion.git_cloner import clone_repository, update_repository
from app.ingestion.parsers.base_parser import ParsedSymbol, ParseResult
from app.ingestion.parsers.python_parser import PythonParser
from app.ingestion.parsers.typescript_parser import TypeScriptParser
from app.ingestion.zip_extractor import extract_zip
from app.models import CodeChunk, File, GraphEdge, IndexingRun, Repository, Symbol
from app.retrieval.chunker import CodeChunkData, chunk_symbols
from app.retrieval.embedder import embed_text, encode_embedding, is_embedding_model_available

logger = logging.getLogger(__name__)

_PARSERS = {
    "python": PythonParser(),
    "typescript": TypeScriptParser(),
    "javascript": TypeScriptParser(),
}


def _get_or_create_repo(db: Session, repo_id: str) -> Repository:
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise ValueError(f"Repository {repo_id} not found")
    return repo


def _update_repo_status(db: Session, repo_id: str, status: str, error: Optional[str] = None) -> None:
    db.query(Repository).filter(Repository.id == repo_id).update(
        {"status": status, "error_message": error, "updated_at": datetime.utcnow()}
    )
    db.commit()


def run_full_indexing(repo_id: str, db: Session) -> None:
    """
    Full indexing pipeline for a repository.

    Steps:
    1. Retrieve repository metadata
    2. Clone (git) or use existing extracted workspace
    3. Filter and parse source files
    4. Store symbols in DB
    5. Build graph edges
    6. Chunk and embed symbols
    7. Update repository statistics
    """
    repo = _get_or_create_repo(db, repo_id)
    run = IndexingRun(
        repository_id=repo_id,
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(run)
    db.commit()

    _update_repo_status(db, repo_id, "processing")
    logger.info("Starting full indexing for repo %s (%s)", repo_id, repo.name)

    workspace = (settings.workspace_path / repo_id).resolve()

    try:
        # Step 1: Prepare workspace
        if repo.source_type == "git":
            if not workspace.exists() or not any(workspace.iterdir()):
                clone_repository(repo.source_url, workspace)
        elif repo.source_type == "zip":
            if not workspace.exists() or not any(workspace.iterdir()):
                raise RuntimeError("ZIP workspace missing; re-upload the file")
        else:
            raise ValueError(f"Unknown source_type: {repo.source_type}")

        # Update workspace path
        repo.workspace_path = str(workspace)

        # Step 2: Cache existing embeddings by content_hash before clearing
        cached_embeddings = _snapshot_embeddings(db, repo_id)
        _clear_existing_data(db, repo_id)

        # Step 3: Parse source files
        all_symbols, file_count, languages = _parse_repository(db, repo_id, workspace)

        # Step 4: Build graph edges
        edge_count = add_edges_from_symbols(repo_id, all_symbols, db)

        # Step 5: Embed chunks (reusing unchanged hashes)
        _embed_chunks(db, repo_id, cached_embeddings=cached_embeddings)

        # Step 6: Update stats
        symbol_count = db.query(Symbol).filter(Symbol.repository_id == repo_id).count()
        db.query(Repository).filter(Repository.id == repo_id).update({
            "status": "completed",
            "file_count": file_count,
            "symbol_count": symbol_count,
            "edge_count": edge_count,
            "languages": ",".join(sorted(languages)),
            "workspace_path": str(workspace),
            "updated_at": datetime.utcnow(),
            "error_message": None,
        })

        run.status = "completed"
        run.completed_at = datetime.utcnow()
        run.files_processed = file_count
        run.symbols_extracted = symbol_count
        db.commit()

        logger.info(
            "Indexing complete for repo %s: %d files, %d symbols, %d edges",
            repo_id, file_count, symbol_count, edge_count,
        )

    except Exception as exc:
        logger.error("Indexing failed for repo %s: %s", repo_id, exc, exc_info=True)
        _update_repo_status(db, repo_id, "failed", str(exc)[:500])
        run.status = "failed"
        run.error_message = str(exc)[:500]
        run.completed_at = datetime.utcnow()
        db.commit()
        raise


def run_incremental_indexing(repo_id: str, db: Session) -> dict[str, int]:
    """
    Incremental indexing pipeline for an already-indexed repository.

    - Detects added, modified, deleted, and renamed files using SHA-256 content hashes.
    - Reparses only added/modified/renamed files while keeping unchanged File, Symbol,
      and CodeChunk rows intact.
    - Reuses cached embeddings across unchanged chunks and file renames.
    - Rebuilds GraphEdge rows cleanly so cross-file edges stay accurate without duplicates.
    - Falls back to full indexing if no prior indexed files exist.

    Returns a summary dict: {"added": ..., "modified": ..., "deleted": ..., "renamed": ..., "unchanged": ...}.
    """
    repo = _get_or_create_repo(db, repo_id)
    existing_files = db.query(File).filter(File.repository_id == repo_id).all()
    if not existing_files:
        run_full_indexing(repo_id, db)
        total = db.query(File).filter(File.repository_id == repo_id).count()
        return {"added": total, "modified": 0, "deleted": 0, "renamed": 0, "unchanged": 0}

    run = IndexingRun(
        repository_id=repo_id,
        status="processing",
        started_at=datetime.utcnow(),
    )
    db.add(run)
    db.commit()
    _update_repo_status(db, repo_id, "processing")

    workspace = (settings.workspace_path / repo_id).resolve()

    try:
        if repo.source_type == "git":
            if not workspace.exists() or not any(workspace.iterdir()):
                clone_repository(repo.source_url, workspace)
            else:
                update_repository(workspace)
        elif repo.source_type == "zip":
            if not workspace.exists() or not any(workspace.iterdir()):
                raise RuntimeError("ZIP workspace missing; re-upload the file")
        else:
            raise ValueError(f"Unknown source_type: {repo.source_type}")

        # Scan current source files on disk
        disk_files: dict[str, tuple[SourceFile, str]] = {}
        languages: set[str] = set()
        for sf in iter_source_files(workspace):
            disk_files[sf.relative_path] = (sf, content_hash(sf.absolute_path))
            languages.add(sf.language)

        db_files: dict[str, File] = {f.file_path: f for f in existing_files}

        deleted_paths = sorted(set(db_files.keys()) - set(disk_files.keys()))
        added_paths = sorted(set(disk_files.keys()) - set(db_files.keys()))
        modified_paths = sorted(
            p for p in (set(db_files.keys()) & set(disk_files.keys()))
            if db_files[p].content_hash != disk_files[p][1]
        )
        unchanged_paths = sorted(
            p for p in (set(db_files.keys()) & set(disk_files.keys()))
            if db_files[p].content_hash == disk_files[p][1]
        )

        # Detect renames by matching SHA-256 content hashes between deleted and added files
        deleted_by_hash: dict[str, list[str]] = {}
        for dp in deleted_paths:
            h = db_files[dp].content_hash
            if h:
                deleted_by_hash.setdefault(h, []).append(dp)

        renamed_pairs: list[tuple[str, str]] = []
        for ap in added_paths:
            new_hash = disk_files[ap][1]
            cands = deleted_by_hash.get(new_hash, [])
            if cands:
                old_path = cands.pop(0)
                renamed_pairs.append((old_path, ap))

        summary = {
            "added": len(added_paths) - len(renamed_pairs),
            "modified": len(modified_paths),
            "deleted": len(deleted_paths) - len(renamed_pairs),
            "renamed": len(renamed_pairs),
            "unchanged": len(unchanged_paths),
        }

        # Fast-path if nothing changed on disk
        if not deleted_paths and not added_paths and not modified_paths:
            symbol_count = db.query(Symbol).filter(Symbol.repository_id == repo_id).count()
            edge_count = db.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).count()
            db.query(Repository).filter(Repository.id == repo_id).update({
                "status": "completed",
                "file_count": len(disk_files),
                "symbol_count": symbol_count,
                "edge_count": edge_count,
                "languages": ",".join(sorted(languages)),
                "updated_at": datetime.utcnow(),
                "error_message": None,
            })
            run.status = "completed"
            run.completed_at = datetime.utcnow()
            run.files_processed = len(disk_files)
            run.symbols_extracted = symbol_count
            db.commit()
            logger.info("Incremental indexing: no changes detected for repo %s", repo_id)
            return summary

        # Cache embeddings for changed/deleted/renamed files so renames & reverts stay fast
        cached_embeddings = _snapshot_embeddings(db, repo_id)
        snippet_cache = _snapshot_symbol_snippet_embeddings(db, repo_id)

        # Clear repository edges (rebuilt cleanly below across unchanged + changed symbols)
        db.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).delete()

        # Remove stale File, Symbol, and CodeChunk records for deleted and modified files
        stale_file_ids = [db_files[p].id for p in (deleted_paths + modified_paths)]
        if stale_file_ids:
            db.query(CodeChunk).filter(CodeChunk.file_id.in_(stale_file_ids)).delete(synchronize_session=False)
            db.query(Symbol).filter(Symbol.file_id.in_(stale_file_ids)).delete(synchronize_session=False)
            db.query(File).filter(File.id.in_(stale_file_ids)).delete(synchronize_session=False)
        db.commit()

        # Parse and store only added + modified files (includes renamed destinations)
        changed_sources = [disk_files[p][0] for p in (added_paths + modified_paths)]
        parsed_changed_map = _parse_and_store_files(db, repo_id, workspace, changed_sources)

        # Load all current symbols in DB and attach parsed call/import/export metadata for graph edges
        all_symbols = db.query(Symbol).filter(Symbol.repository_id == repo_id).all()
        parsed_meta_by_key: dict[str, ParsedSymbol] = dict(parsed_changed_map)

        # Lightweight AST re-read of unchanged files solely to populate transient edge metadata
        for upath in unchanged_paths:
            sf = disk_files[upath][0]
            parser = _PARSERS.get(sf.language)
            if parser is None:
                continue
            try:
                res = parser.parse_file(sf.absolute_path, workspace)
                for ps in res.symbols:
                    parsed_meta_by_key[ps.symbol_key(repo_id)] = ps
            except Exception as exc:
                logger.warning("AST reload failed for unchanged file %s: %s", upath, exc)

        _attach_parsed_metadata(all_symbols, parsed_meta_by_key)

        # Rebuild graph edges cleanly (zero duplicates, zero stale edges)
        edge_count = add_edges_from_symbols(repo_id, all_symbols, db)

        # Embed only newly added chunks (unchanged chunks already have embeddings)
        _embed_chunks(db, repo_id, cached_embeddings=cached_embeddings, snippet_cache=snippet_cache)

        file_count = len(disk_files)
        symbol_count = len(all_symbols)
        db.query(Repository).filter(Repository.id == repo_id).update({
            "status": "completed",
            "file_count": file_count,
            "symbol_count": symbol_count,
            "edge_count": edge_count,
            "languages": ",".join(sorted(languages)),
            "workspace_path": str(workspace),
            "updated_at": datetime.utcnow(),
            "error_message": None,
        })

        run.status = "completed"
        run.completed_at = datetime.utcnow()
        run.files_processed = len(changed_sources)
        run.symbols_extracted = symbol_count
        db.commit()

        logger.info(
            "Incremental indexing complete for repo %s: %s (total files=%d, symbols=%d, edges=%d)",
            repo_id, summary, file_count, symbol_count, edge_count,
        )
        return summary

    except Exception as exc:
        logger.error("Incremental indexing failed for repo %s: %s", repo_id, exc, exc_info=True)
        _update_repo_status(db, repo_id, "failed", str(exc)[:500])
        run.status = "failed"
        run.error_message = str(exc)[:500]
        run.completed_at = datetime.utcnow()
        db.commit()
        raise


def _snapshot_embeddings(db: Session, repo_id: str) -> dict[str, tuple[bytes, str, int]]:
    """Snapshot existing embeddings for reuse across re-indexing when content_hash is unchanged."""
    cache: dict[str, tuple[bytes, str, int]] = {}
    chunks = (
        db.query(CodeChunk)
        .filter(
            CodeChunk.repository_id == repo_id,
            CodeChunk.embedding.isnot(None),
            CodeChunk.embedding_model == settings.embedding_model,
        )
        .all()
    )
    for c in chunks:
        if c.embedding and c.embedding_model and c.embedding_dim:
            cache[c.content_hash] = (c.embedding, c.embedding_model, c.embedding_dim)
    return cache


def _snippet_cache_key(sym: Symbol) -> tuple[str, str, str]:
    """Build a rename-resilient cache key for a symbol's embedding."""
    qname = "" if sym.symbol_type == "module" else sym.qualified_name
    return (qname, sym.symbol_type, sym.source_snippet or "")


def _snapshot_symbol_snippet_embeddings(db: Session, repo_id: str) -> dict[tuple[str, str, str], tuple[bytes, str, int]]:
    """Snapshot embeddings keyed by symbol metadata + snippet for rename reuse."""
    cache: dict[tuple[str, str, str], tuple[bytes, str, int]] = {}
    rows = (
        db.query(CodeChunk, Symbol)
        .join(Symbol, CodeChunk.symbol_id == Symbol.id)
        .filter(
            CodeChunk.repository_id == repo_id,
            CodeChunk.embedding.isnot(None),
            CodeChunk.embedding_model == settings.embedding_model,
        )
        .all()
    )
    for chunk, sym in rows:
        if chunk.embedding and chunk.embedding_model and chunk.embedding_dim and sym.source_snippet:
            cache[_snippet_cache_key(sym)] = (
                chunk.embedding,
                chunk.embedding_model,
                chunk.embedding_dim,
            )
    return cache


def _parse_and_store_files(
    db: Session,
    repo_id: str,
    workspace: Path,
    source_files: list[SourceFile],
) -> dict[str, ParsedSymbol]:
    """Parse a specific list of SourceFile items and persist File, Symbol, and CodeChunk rows."""
    sym_key_to_parsed: dict[str, ParsedSymbol] = {}

    for source_file in source_files:
        chash = content_hash(source_file.absolute_path)
        file_record = File(
            repository_id=repo_id,
            file_path=source_file.relative_path,
            language=source_file.language,
            size_bytes=source_file.size_bytes,
            content_hash=chash,
            line_count=_count_lines(source_file.absolute_path),
        )
        db.add(file_record)
        db.flush()

        parser = _PARSERS.get(source_file.language)
        if parser is None:
            continue

        try:
            result: ParseResult = parser.parse_file(source_file.absolute_path, workspace)
        except Exception as exc:
            logger.warning("Parser error for %s: %s", source_file.relative_path, exc)
            continue

        if result.errors:
            logger.debug("Parse warnings for %s: %s", source_file.relative_path, result.errors)

        for parsed_sym in result.symbols:
            key = parsed_sym.symbol_key(repo_id)
            sym_orm = Symbol(
                repository_id=repo_id,
                file_id=file_record.id,
                symbol_key=key,
                name=parsed_sym.name,
                qualified_name=parsed_sym.qualified_name,
                symbol_type=parsed_sym.symbol_type,
                file_path=parsed_sym.file_path,
                start_line=parsed_sym.start_line,
                end_line=parsed_sym.end_line,
                source_snippet=parsed_sym.source_snippet[:3000],
                docstring=parsed_sym.docstring,
                is_test=parsed_sym.is_test,
                language=parsed_sym.language,
            )
            db.add(sym_orm)
            db.flush()

            for chunk_data in chunk_symbols([parsed_sym]):
                db.add(
                    CodeChunk(
                        repository_id=repo_id,
                        file_id=file_record.id,
                        symbol_id=sym_orm.id,
                        file_path=chunk_data.file_path,
                        start_line=chunk_data.start_line,
                        end_line=chunk_data.end_line,
                        source_text=chunk_data.source_text,
                        language=chunk_data.language,
                        content_hash=chunk_data.content_hash,
                    )
                )

            sym_key_to_parsed[key] = parsed_sym

        db.flush()

    db.commit()
    return sym_key_to_parsed


def _attach_parsed_metadata(
    symbol_orms: list[Symbol],
    parsed_by_key: dict[str, ParsedSymbol],
) -> None:
    """Attach transient AST relationships onto Symbol ORM objects for edge building."""
    for sym_orm in symbol_orms:
        parsed = parsed_by_key.get(sym_orm.symbol_key)
        if parsed:
            sym_orm._parsed_calls = parsed.calls
            sym_orm._parsed_base_classes = parsed.base_classes
            sym_orm._parsed_imports = parsed.imports
            sym_orm._parsed_import_bindings = parsed.import_bindings
            sym_orm._parsed_exports = parsed.exports
            sym_orm._parsed_parent_qname = parsed.parent_qualified_name


def _clear_existing_data(db: Session, repo_id: str) -> None:
    """Remove all symbols, edges, and chunks for a repository (for full reindex)."""
    db.query(CodeChunk).filter(CodeChunk.repository_id == repo_id).delete()
    db.query(GraphEdge).filter(GraphEdge.repository_id == repo_id).delete()
    db.query(Symbol).filter(Symbol.repository_id == repo_id).delete()
    db.query(File).filter(File.repository_id == repo_id).delete()
    db.commit()


def _parse_repository(
    db: Session,
    repo_id: str,
    workspace: Path,
) -> tuple[list[Symbol], int, set[str]]:
    """Parse all source files and persist symbols. Returns (symbol_orm_list, file_count, language_set)."""
    source_files = list(iter_source_files(workspace))
    languages = {sf.language for sf in source_files}
    sym_key_to_parsed = _parse_and_store_files(db, repo_id, workspace, source_files)

    symbol_orms = db.query(Symbol).filter(Symbol.repository_id == repo_id).all()
    _attach_parsed_metadata(symbol_orms, sym_key_to_parsed)
    return symbol_orms, len(source_files), languages


def _embed_chunks(
    db: Session,
    repo_id: str,
    cached_embeddings: Optional[dict[str, tuple[bytes, str, int]]] = None,
    snippet_cache: Optional[dict[tuple[str, str, str], tuple[bytes, str, int]]] = None,
) -> None:
    """Generate and store embeddings for all unembedded chunks, reusing cached hashes/renames."""
    chunks = db.query(CodeChunk).filter(
        CodeChunk.repository_id == repo_id,
        CodeChunk.embedding.is_(None),
    ).all()

    logger.info("Embedding %d chunks for repo %s", len(chunks), repo_id)
    embedded = 0
    reused = 0
    cache = cached_embeddings or {}
    sym_cache = snippet_cache or {}

    sym_by_id: dict[str, Symbol] = {}
    if sym_cache and chunks:
        sym_ids = [c.symbol_id for c in chunks if c.symbol_id]
        if sym_ids:
            sym_by_id = {
                s.id: s for s in db.query(Symbol).filter(Symbol.id.in_(sym_ids)).all()
            }

    for chunk in chunks:
        cached = cache.get(chunk.content_hash)
        if cached is None and chunk.symbol_id and chunk.symbol_id in sym_by_id:
            sym = sym_by_id[chunk.symbol_id]
            cached = sym_cache.get(_snippet_cache_key(sym))

        if cached is not None:
            blob, model_name, dim = cached
            chunk.embedding = blob
            chunk.embedding_model = model_name
            chunk.embedding_dim = dim
            reused += 1
            embedded += 1
            continue

        embedding = embed_text(chunk.source_text)
        if embedding is None:
            if not is_embedding_model_available():
                logger.warning(
                    "Embedding model '%s' is unavailable; skipping remaining chunk embeddings (lexical search will be used).",
                    settings.embedding_model,
                )
                break
            continue

        chunk.embedding = encode_embedding(embedding)
        chunk.embedding_model = settings.embedding_model
        chunk.embedding_dim = len(embedding)
        embedded += 1

    db.commit()
    logger.info("Embedded %d/%d chunks (%d reused from cache)", embedded, len(chunks), reused)


def _count_lines(path: Path) -> int:
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    except Exception:
        return 0


def create_repository_record(
    db: Session,
    name: str,
    source_type: str,
    source_url: Optional[str] = None,
) -> Repository:
    """Create a new Repository record with pending status."""
    repo = Repository(
        name=name,
        source_type=source_type,
        source_url=source_url,
        status="pending",
    )
    db.add(repo)
    db.commit()
    db.refresh(repo)
    return repo
