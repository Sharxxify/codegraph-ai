"""GraphRAG orchestrator: retrieve → graph-expand → prompt → answer."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.graph.builder import build_graph_from_db
from app.graph.queries import (
    get_callers,
    get_callees,
    get_imports,
    get_importers,
    get_inheritance_chain,
    get_related_tests,
)
from app.llm.client import OllamaClient
from app.llm.prompts import GRAPHRAG_SYSTEM_PROMPT, build_graphrag_prompt
from app.retrieval.search import hybrid_search, SearchResult

logger = logging.getLogger(__name__)


@dataclass
class AskResponse:
    """Structured response from the GraphRAG pipeline."""
    answer: str
    evidence: list[dict]        # source chunks used
    graph_context: list[dict]   # graph relationships included
    symbol_ids: list[str]       # relevant symbol IDs
    retrieval_metadata: dict    # debugging information
    citations: list[dict] = None

    def __post_init__(self) -> None:
        if self.citations is None:
            self.citations = []


def ask_question(
    question: str,
    repo_id: str,
    db: Session,
    ollama_client: OllamaClient,
    top_k: int = 8,
    graph_depth: int = 1,
) -> AskResponse:
    """
    Full GraphRAG pipeline:
    1. Semantic + lexical search for relevant code chunks
    2. Identify graph nodes for retrieved chunks
    3. Traverse graph for callers, callees, imports, inheritance, and tests
    4. Build grounded prompt with budget enforcement
    5. Call Ollama
    6. Return structured response with verified citations backed by retrieved evidence
    """
    # Step 1: Retrieve candidate chunks
    search_results: list[SearchResult] = hybrid_search(question, repo_id, db, top_k=top_k)
    logger.info("Retrieved %d chunks for query: %s", len(search_results), question[:80])

    # Step 2: Identify symbol IDs from search results
    symbol_ids_from_search: list[str] = [
        r.symbol_id for r in search_results if r.symbol_id
    ]

    # Step 3: Graph traversal for context expansion
    graph_context: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()
    all_symbol_ids: set[str] = set(symbol_ids_from_search)

    def _push_edge(edge: dict, label: str, peer_key: str) -> None:
        src_id = edge.get("source", {}).get("id", "")
        tgt_id = edge.get("target", {}).get("id", "")
        key = (src_id, tgt_id, label)
        if key not in seen_edges:
            seen_edges.add(key)
            graph_context.append({**edge, "relationship_type": label})
            peer_id = edge.get(peer_key, {}).get("id")
            if peer_id:
                all_symbol_ids.add(peer_id)

    if symbol_ids_from_search:
        try:
            G = build_graph_from_db(repo_id, db)
            frontier = list(dict.fromkeys(symbol_ids_from_search))[:5]
            visited_expand: set[str] = set()
            for _hop in range(max(1, min(graph_depth, 2))):
                next_frontier: list[str] = []
                for sym_id in frontier:
                    if sym_id in visited_expand:
                        continue
                    visited_expand.add(sym_id)
                    for caller in get_callers(G, sym_id)[:4]:
                        _push_edge(caller, "CALLS (caller)", "source")
                        next_frontier.append(caller["source"]["id"])
                    for callee in get_callees(G, sym_id)[:4]:
                        _push_edge(callee, "CALLS (callee)", "target")
                        next_frontier.append(callee["target"]["id"])
                    for imp in get_imports(G, sym_id)[:3]:
                        _push_edge(imp, "IMPORTS", "target")
                    for importer in get_importers(G, sym_id)[:3]:
                        _push_edge(importer, "IMPORTS (importer)", "source")
                    for inh in get_inheritance_chain(G, sym_id)[:2]:
                        _push_edge(inh, "INHERITS", "target")
                    for test in get_related_tests(G, sym_id)[:3]:
                        _push_edge(test, "TESTS", "source")
                frontier = next_frontier[:6]
        except Exception as exc:
            logger.warning("Graph traversal failed (non-fatal): %s", exc)

    # Step 4: Build evidence blocks & authoritative citations
    evidence_blocks = [
        {
            "file_path": r.file_path,
            "start_line": r.start_line,
            "end_line": r.end_line,
            "source_text": r.source_text,
            "score": round(r.score, 4),
            "chunk_id": r.chunk_id,
            "symbol_id": r.symbol_id,
        }
        for r in search_results
    ]

    citations = [
        {
            "index": i + 1,
            "label": f"{r.file_path}:L{r.start_line}-L{r.end_line}",
            "file_path": r.file_path,
            "start_line": r.start_line,
            "end_line": r.end_line,
            "symbol_id": r.symbol_id,
            "chunk_id": r.chunk_id,
            "score": round(r.score, 4),
        }
        for i, r in enumerate(search_results)
    ]

    # Step 5: Build prompt with context budget
    prompt = build_graphrag_prompt(
        question=question,
        evidence_blocks=evidence_blocks,
        graph_context=graph_context,
        max_chars=settings.max_context_chars,
    )

    # Step 6: Call LLM
    insufficient_evidence = len(evidence_blocks) == 0
    try:
        raw_answer = ollama_client.generate(prompt=prompt, system_prompt=GRAPHRAG_SYSTEM_PROMPT)
        if insufficient_evidence:
            answer = (
                "The provided evidence does not contain enough information to answer this question. "
                "No matching indexed code chunks were found in the repository for this query."
            )
        else:
            answer = raw_answer
    except RuntimeError as exc:
        answer = f"⚠️ LLM unavailable: {exc}"
        logger.error("LLM call failed: %s", exc)

    return AskResponse(
        answer=answer,
        evidence=evidence_blocks,
        graph_context=graph_context,
        symbol_ids=list(all_symbol_ids),
        citations=citations,
        retrieval_metadata={
            "search_results_count": len(search_results),
            "graph_context_count": len(graph_context),
            "prompt_length": len(prompt),
            "model": ollama_client.model,
            "insufficient_evidence": insufficient_evidence,
        },
    )
