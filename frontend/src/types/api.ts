export type RepoStatus = "pending" | "processing" | "completed" | "failed";

export interface HealthResponse {
  status: string;
  database: string;
  ollama: "ok" | "unavailable" | string;
  ollama_model: string;
  embedding_model: string;
  embedding_available: boolean;
  version: string;
}

export interface Repository {
  id: string;
  name: string;
  source_type: "git" | "zip" | string;
  source_url: string | null;
  status: RepoStatus;
  error_message: string | null;
  file_count: number;
  symbol_count: number;
  edge_count: number;
  languages: string | null;
  created_at: string;
  updated_at: string;
}

export interface RepositoryListResponse {
  items: Repository[];
  total: number;
}

export interface LatestRunInfo {
  id: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  files_processed: number;
  symbols_extracted: number;
  error_message?: string | null;
}

export interface IndexingStatusResponse {
  repository_id: string;
  status: RepoStatus;
  file_count: number;
  symbol_count: number;
  edge_count: number;
  error_message: string | null;
  latest_run: LatestRunInfo | null;
}

export interface SymbolItem {
  id: string;
  name: string;
  qualified_name: string;
  symbol_type: string;
  file_path: string;
  start_line: number;
  end_line: number;
  language: string;
  is_test: boolean;
  docstring: string | null;
}

export interface GraphNodeData {
  id: string;
  name: string;
  qualified_name: string;
  symbol_type: string;
  file_path: string;
  start_line: number;
  end_line: number;
  is_test: boolean;
  language: string;
}

export interface GraphEdgeData {
  source: string;
  target: string;
  relationship_type: string;
  confidence: number;
}

export interface GraphResponse {
  nodes: GraphNodeData[];
  edges: GraphEdgeData[];
  total_nodes: number;
  total_edges: number;
}

export interface GraphEdgeRelation {
  source: GraphNodeData;
  target: GraphNodeData;
  relationship_type: string;
  confidence: number;
  source_file?: string | null;
  source_line?: number | null;
  is_test?: boolean;
}

export interface SymbolDetailResponse extends SymbolItem {
  source_snippet: string | null;
  callers: GraphEdgeRelation[];
  callees: GraphEdgeRelation[];
  imports: GraphEdgeRelation[];
  importers: GraphEdgeRelation[];
  related_tests: GraphEdgeRelation[];
  inheritance: GraphEdgeRelation[];
}

export interface SymbolListResponse {
  items: SymbolItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface FileItem {
  id: string;
  file_path: string;
  language: string | null;
  size_bytes: number;
  line_count: number;
}

export interface FileListResponse {
  items: FileItem[];
  total: number;
}

export interface SourceSnippetResponse {
  file_path: string;
  language: string | null;
  start_line: number;
  end_line: number;
  total_lines: number;
  content: string;
}

export interface SearchResultItem {
  chunk_id: string;
  symbol_id: string | null;
  file_path: string;
  start_line: number;
  end_line: number;
  source_text: string;
  language: string;
  score: number;
  match_type: string;
}

export interface SearchResponse {
  query: string;
  results: SearchResultItem[];
  total: number;
}

export interface EvidenceBlock {
  file_path: string;
  start_line: number;
  end_line: number;
  source_text: string;
  score: number;
  chunk_id: string;
  symbol_id: string | null;
}

export interface CitationItem {
  index: number;
  label: string;
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_id: string | null;
  chunk_id: string;
  score: number;
}

export interface AskResponse {
  question: string;
  answer: string;
  evidence: EvidenceBlock[];
  graph_context: GraphEdgeRelation[];
  symbol_ids: string[];
  citations: CitationItem[];
  retrieval_metadata: {
    search_results_count?: number;
    graph_context_count?: number;
    prompt_length?: number;
    model?: string;
    insufficient_evidence?: boolean;
  };
}

export interface ImpactNode {
  symbol_id: string;
  name: string;
  qualified_name: string;
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_type: string;
  relationship_path: string[];
  depth: number;
  is_direct: boolean;
  is_test: boolean;
}

export interface ImpactPathNode {
  id: string;
  name: string;
  qualified_name: string;
  file_path: string;
  symbol_type: string;
}

export interface ImpactResponse {
  target_symbol_id: string;
  target_name: string;
  direct_dependents: ImpactNode[];
  transitive_dependents: ImpactNode[];
  related_tests: GraphEdgeRelation[];
  dependency_paths: string[][];
  dependency_path_nodes: ImpactPathNode[][];
  total_affected: number;
  cycles_detected: boolean;
  llm_summary: string | null;
}

export interface HighlyConnectedNode extends GraphNodeData {
  total_degree: number;
  in_degree: number;
  out_degree: number;
}

export interface DependencyCluster {
  size: number;
  sample_nodes: GraphNodeData[];
}

export interface InsightsResponse {
  circular_dependencies: string[][];
  circular_module_dependencies: GraphNodeData[][];
  highly_connected: HighlyConnectedNode[];
  isolated_nodes: GraphNodeData[];
  dependency_clusters: DependencyCluster[];
  total_nodes: number;
  total_edges: number;
  coupling_summary: string;
  metrics_explanation: Record<string, string>;
}

export type AppView =
  | "dashboard"
  | "repositories"
  | "graph"
  | "assistant"
  | "impact"
  | "insights";

export interface SourceInspectionTarget {
  filePath: string;
  startLine?: number;
  endLine?: number;
  symbolId?: string | null;
  title?: string;
}
