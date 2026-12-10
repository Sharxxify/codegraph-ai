import type {
  AskResponse,
  FileListResponse,
  GraphResponse,
  HealthResponse,
  ImpactResponse,
  IndexingStatusResponse,
  InsightsResponse,
  Repository,
  RepositoryListResponse,
  SearchResponse,
  SourceSnippetResponse,
  SymbolDetailResponse,
  SymbolListResponse,
} from "../types/api";

export const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  let response: Response;
  try {
    response = await fetch(url, init);
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Network request failed";
    throw new ApiError(
      0,
      `Cannot reach backend at ${API_BASE_URL}. (${message})`
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  let body: unknown = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    body = await response.json().catch(() => null);
  } else {
    body = await response.text().catch(() => null);
  }

  if (!response.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? String((body as { detail: unknown }).detail)
        : typeof body === "string" && body
          ? body
          : `Request failed with HTTP ${response.status}`;
    throw new ApiError(response.status, detail);
  }

  return body as T;
}

export const api = {
  getHealth(): Promise<HealthResponse> {
    return request<HealthResponse>("/health");
  },

  listRepositories(): Promise<RepositoryListResponse> {
    return request<RepositoryListResponse>("/api/repositories");
  },

  getRepository(repoId: string): Promise<Repository> {
    return request<Repository>(`/api/repositories/${encodeURIComponent(repoId)}`);
  },

  createGitRepository(payload: {
    url: string;
    name?: string;
  }): Promise<Repository> {
    return request<Repository>("/api/repositories", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  uploadZipRepository(file: File): Promise<Repository> {
    const formData = new FormData();
    formData.append("file", file);
    return request<Repository>("/api/repositories/upload", {
      method: "POST",
      body: formData,
    });
  },

  reindexRepository(repoId: string): Promise<{ message: string; repository_id: string }> {
    return request(`/api/repositories/${encodeURIComponent(repoId)}/index`, {
      method: "POST",
    });
  },

  getIndexingStatus(repoId: string): Promise<IndexingStatusResponse> {
    return request<IndexingStatusResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/status`
    );
  },

  deleteRepository(repoId: string): Promise<void> {
    return request<void>(`/api/repositories/${encodeURIComponent(repoId)}`, {
      method: "DELETE",
    });
  },

  getGraph(
    repoId: string,
    params: {
      center_symbol_id?: string;
      depth?: number;
      symbol_types?: string[];
      relationship_types?: string[];
      search?: string;
      max_nodes?: number;
    } = {}
  ): Promise<GraphResponse> {
    const qs = new URLSearchParams();
    if (params.center_symbol_id) qs.set("center_symbol_id", params.center_symbol_id);
    if (params.depth) qs.set("depth", String(params.depth));
    if (params.symbol_types && params.symbol_types.length > 0) {
      qs.set("symbol_types", params.symbol_types.join(","));
    }
    if (params.relationship_types && params.relationship_types.length > 0) {
      qs.set("relationship_types", params.relationship_types.join(","));
    }
    if (params.search) qs.set("search", params.search);
    if (params.max_nodes) qs.set("max_nodes", String(params.max_nodes));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<GraphResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/graph${suffix}`
    );
  },

  listSymbols(
    repoId: string,
    params: {
      page?: number;
      page_size?: number;
      symbol_type?: string;
      file_path?: string;
      search?: string;
    } = {}
  ): Promise<SymbolListResponse> {
    const qs = new URLSearchParams();
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    if (params.symbol_type) qs.set("symbol_type", params.symbol_type);
    if (params.file_path) qs.set("file_path", params.file_path);
    if (params.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<SymbolListResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/symbols${suffix}`
    );
  },

  getSymbolDetail(repoId: string, symbolId: string): Promise<SymbolDetailResponse> {
    return request<SymbolDetailResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/symbols/${encodeURIComponent(symbolId)}`
    );
  },

  listFiles(repoId: string): Promise<FileListResponse> {
    return request<FileListResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/files`
    );
  },

  getSourceSnippet(
    repoId: string,
    filePath: string,
    startLine = 1,
    endLine?: number
  ): Promise<SourceSnippetResponse> {
    const qs = new URLSearchParams({
      file_path: filePath,
      start_line: String(startLine),
    });
    if (endLine !== undefined) qs.set("end_line", String(endLine));
    return request<SourceSnippetResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/source?${qs.toString()}`
    );
  },

  searchCode(
    repoId: string,
    payload: { query: string; language?: string; top_k?: number }
  ): Promise<SearchResponse> {
    return request<SearchResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/search`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );
  },

  askQuestion(
    repoId: string,
    payload: { question: string; top_k?: number }
  ): Promise<AskResponse> {
    return request<AskResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/ask`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );
  },

  analyzeImpact(
    repoId: string,
    payload: {
      symbol_id?: string;
      file_path?: string;
      max_depth?: number;
      include_llm_summary?: boolean;
    }
  ): Promise<ImpactResponse> {
    return request<ImpactResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/impact`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    );
  },

  getInsights(repoId: string): Promise<InsightsResponse> {
    return request<InsightsResponse>(
      `/api/repositories/${encodeURIComponent(repoId)}/insights`
    );
  },
};
