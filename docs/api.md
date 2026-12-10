# CodeGraph AI — REST API Reference

Base URL (local dev): `http://localhost:8000`

Interactive OpenAPI docs: `/docs` (Swagger UI) and `/redoc`.

---

## Health

### `GET /health`
Reports backend, database, local Ollama LLM, and embedding model availability.

Response (`200 OK`):
```json
{
  "status": "ok",
  "database": "ok",
  "ollama": "ok",
  "ollama_model": "qwen2.5-coder:7b",
  "embedding_model": "nomic-embed-text",
  "embedding_available": false,
  "version": "0.1.0"
}
```

---

## Repositories & Ingestion

### `POST /api/repositories`
Register a public Git repository and queue background indexing.

Request body:
```json
{
  "url": "https://github.com/org/repo.git",
  "name": "optional-display-name"
}
```
- Rejects `file://`, non-HTTP/Git/SSH schemes, and private/loopback IP literals (`400 Bad Request`).
- Strips URL credentials before persistence.

Response (`201 Created`): `RepositoryResponse`.

### `POST /api/repositories/upload`
Upload a `.zip` archive (`multipart/form-data`, field name `file`) and queue background indexing.
- Enforces `.zip` extension (`400`), size limit `MAX_REPO_SIZE_MB` (`413`), and ZIP path traversal checks (`400`).

Response (`201 Created`): `RepositoryResponse`.

### `GET /api/repositories`
List all indexed repositories (`{ "items": RepositoryResponse[], "total": number }`).

### `GET /api/repositories/{repo_id}`
Get metadata for one repository (`404` if not found).

### `POST /api/repositories/{repo_id}/index`
Trigger a full re-index (`202 Accepted`; `409` if already `processing`).

### `GET /api/repositories/{repo_id}/status`
Get indexing progress, counts (`file_count`, `symbol_count`, `edge_count`), `error_message`, and `latest_run`.

### `DELETE /api/repositories/{repo_id}`
Delete a repository, its workspace directory, and all persisted symbols, edges, files, and chunks (`204 No Content`).

---

## Code Exploration & Graph

### `GET /api/repositories/{repo_id}/graph`
Return nodes and edges for visualization.

Query parameters:
- `center_symbol_id` (optional): return BFS neighborhood around this symbol.
- `depth` (int `1..3`, default `1`): neighborhood hop depth when `center_symbol_id` is set.
- `symbol_types` (optional CSV, e.g. `module,class,function,method`): filter node types.
- `relationship_types` (optional CSV, e.g. `CALLS,IMPORTS,INHERITS,CONTAINS,EXPORTS,TESTS`): filter edge types.
- `search` (optional string): match symbol names / qualified names and expand 1 hop.
- `max_nodes` (int `1..500`, default `150`): cap returned nodes (prioritizes connected symbols).

Response (`200 OK`): `{ "nodes": GraphNodeResponse[], "edges": GraphEdgeResponse[], "total_nodes": number, "total_edges": number }`.

### `GET /api/repositories/{repo_id}/symbols`
Paginated list of extracted symbols.

Query parameters: `page` (default `1`), `page_size` (`1..200`, default `50`), `symbol_type`, `file_path`, `search`.

### `GET /api/repositories/{repo_id}/symbols/{symbol_id}`
Detailed symbol view including `source_snippet`, `callers`, `callees`, `imports`, `importers`, `related_tests`, and `inheritance`.

### `GET /api/repositories/{repo_id}/files`
List indexed source files (`{ "items": FileResponse[], "total": number }`).

### `GET /api/repositories/{repo_id}/source`
Read bounded lines from an indexed source file inside the repository workspace.

Query parameters: `file_path` (required), `start_line` (default `1`), `end_line` (optional, max 400 lines per request).

---

## Search, GraphRAG, Impact & Insights

> Note: These endpoints require repository `status === "completed"` (`409` if `pending`/`processing`, `422` if `failed`).

### `POST /api/repositories/{repo_id}/search`
Hybrid semantic + lexical code search.
```json
{ "query": "calculate_price", "language": "python", "top_k": 10 }
```
Falls back cleanly to lexical search when embeddings are unavailable.

### `POST /api/repositories/{repo_id}/ask`
Ask a natural-language question answered by the local Ollama model from retrieved code evidence and graph relationships.
```json
{ "question": "Where is authentication implemented?", "top_k": 8 }
```
Returns `answer`, `evidence`, `graph_context`, `symbol_ids`, `citations` (each containing `index`, `label`, `file_path`, `start_line`, `end_line`, `symbol_id`, `chunk_id`, `score`), and `retrieval_metadata`.

### `GET /api/repositories/{repo_id}/impact/{symbol_id}`
Query params: `max_depth` (default `4`), `include_llm_summary` (default `true`).

### `POST /api/repositories/{repo_id}/impact`
Run deterministic change-impact analysis by either `symbol_id` or `file_path`:
```json
{ "symbol_id": "...", "file_path": null, "max_depth": 4, "include_llm_summary": true }
```
Returns `target_symbol_id`, `target_name`, `direct_dependents`, `transitive_dependents`, `related_tests`, `dependency_paths`, `dependency_path_nodes`, `total_affected`, `cycles_detected`, and optional `llm_summary`.

### `GET /api/repositories/{repo_id}/insights`
Returns `circular_dependencies`, `circular_module_dependencies`, `highly_connected`, `isolated_nodes`, `dependency_clusters`, `total_nodes`, `total_edges`, `coupling_summary`, and `metrics_explanation`.
