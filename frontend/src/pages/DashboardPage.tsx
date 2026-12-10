import { useEffect, useState, type FormEvent } from "react";
import {
  Bot,
  Boxes,
  FileCode2,
  FolderGit2,
  GitFork,
  Network,
  RefreshCw,
  Search,
  Share2,
} from "lucide-react";
import { api } from "../services/api";
import type {
  AppView,
  FileItem,
  IndexingStatusResponse,
  Repository,
  SearchResultItem,
  SourceInspectionTarget,
} from "../types/api";
import { StatusBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "../components/UiPrimitives";

interface DashboardPageProps {
  repo: Repository | null;
  onNavigate: (view: AppView) => void;
  onInspectSource: (target: SourceInspectionTarget) => void;
  onRefreshRepos: () => Promise<void>;
}

export function DashboardPage({
  repo,
  onNavigate,
  onInspectSource,
  onRefreshRepos,
}: DashboardPageProps) {
  const [statusData, setStatusData] = useState<IndexingStatusResponse | null>(null);
  const [files, setFiles] = useState<FileItem[]>([]);
  const [loadingMeta, setLoadingMeta] = useState(false);
  const [metaError, setMetaError] = useState<string | null>(null);
  const [reindexing, setReindexing] = useState(false);

  // Code search state
  const [query, setQuery] = useState("");
  const [language, setLanguage] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [results, setResults] = useState<SearchResultItem[] | null>(null);

  useEffect(() => {
    if (!repo) return;
    let cancelled = false;
    setLoadingMeta(true);
    setMetaError(null);
    setResults(null);

    void (async () => {
      try {
        const [st, fl] = await Promise.all([
          api.getIndexingStatus(repo.id),
          api.listFiles(repo.id).catch(() => ({ items: [], total: 0 })),
        ]);
        if (!cancelled) {
          setStatusData(st);
          setFiles(fl.items);
        }
      } catch (err) {
        if (!cancelled) {
          setMetaError(
            err instanceof Error ? err.message : "Failed to load repository details"
          );
        }
      } finally {
        if (!cancelled) setLoadingMeta(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [repo?.id, repo?.status, repo?.updated_at]);

  async function handleReindex() {
    if (!repo) return;
    setReindexing(true);
    setMetaError(null);
    try {
      await api.reindexRepository(repo.id);
      await onRefreshRepos();
    } catch (err) {
      setMetaError(
        err instanceof Error ? err.message : "Failed to start re-indexing"
      );
    } finally {
      setReindexing(false);
    }
  }

  async function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (!repo || !query.trim()) return;
    setSearching(true);
    setSearchError(null);
    try {
      const res = await api.searchCode(repo.id, {
        query: query.trim(),
        language: language || undefined,
        top_k: 12,
      });
      setResults(res.results);
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setSearching(false);
    }
  }

  if (!repo) {
    return (
      <EmptyState
        icon={<FolderGit2 className="w-6 h-6" />}
        title="No Repository Selected"
        description="Add a public Git repository URL or upload a ZIP archive to parse symbols, build the dependency graph, and explore the codebase."
        action={
          <button
            type="button"
            onClick={() => onNavigate("repositories")}
            className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-sm font-medium text-white transition-colors cursor-pointer"
          >
            Ingest a Repository
          </button>
        }
      />
    );
  }

  const languages = (repo.languages || "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
  const latestRun = statusData?.latest_run;

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      {metaError && <ErrorBanner message={metaError} />}

      {/* Repo Overview Header */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <div className="flex items-center gap-3 flex-wrap">
            <h2 className="text-xl font-bold text-zinc-100">{repo.name}</h2>
            <StatusBadge status={repo.status} />
            <span className="rounded border border-zinc-700 bg-zinc-800 px-2 py-0.5 text-xs font-mono text-zinc-300 uppercase">
              {repo.source_type}
            </span>
          </div>
          {repo.source_url && (
            <p className="text-xs font-mono text-zinc-400 truncate max-w-2xl">
              {repo.source_url}
            </p>
          )}
          <div className="flex items-center gap-2 pt-1 flex-wrap">
            {languages.length > 0 ? (
              languages.map((lang) => (
                <span
                  key={lang}
                  className="rounded-md bg-indigo-500/10 border border-indigo-500/30 px-2 py-0.5 text-xs font-mono text-indigo-300"
                >
                  {lang}
                </span>
              ))
            ) : (
              <span className="text-xs text-zinc-500">
                No detected languages yet
              </span>
            )}
          </div>
          {repo.error_message && (
            <p className="text-xs text-red-400 pt-1">{repo.error_message}</p>
          )}
        </div>

        {/* Quick Actions */}
        <div className="flex items-center gap-2 flex-wrap">
          <button
            type="button"
            disabled={repo.status !== "completed"}
            onClick={() => onNavigate("graph")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 disabled:cursor-not-allowed px-3 py-2 text-xs font-medium text-white transition-colors cursor-pointer"
          >
            <Network className="w-3.5 h-3.5" />
            Explore Graph
          </button>
          <button
            type="button"
            disabled={repo.status !== "completed"}
            onClick={() => onNavigate("assistant")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-800 hover:bg-zinc-700 disabled:opacity-40 disabled:cursor-not-allowed px-3 py-2 text-xs font-medium text-zinc-100 transition-colors cursor-pointer"
          >
            <Bot className="w-3.5 h-3.5 text-indigo-400" />
            Ask AI
          </button>
          <button
            type="button"
            disabled={repo.status !== "completed"}
            onClick={() => onNavigate("impact")}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-800 hover:bg-zinc-700 disabled:opacity-40 disabled:cursor-not-allowed px-3 py-2 text-xs font-medium text-zinc-100 transition-colors cursor-pointer"
          >
            <GitFork className="w-3.5 h-3.5 text-amber-400" />
            Impact Analysis
          </button>
          <button
            type="button"
            disabled={reindexing || repo.status === "processing"}
            onClick={() => void handleReindex()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-700 bg-zinc-900 hover:bg-zinc-800 disabled:opacity-40 px-3 py-2 text-xs font-medium text-zinc-300 transition-colors cursor-pointer"
          >
            <RefreshCw
              className={`w-3.5 h-3.5 ${reindexing ? "animate-spin" : ""}`}
            />
            Re-index
          </button>
        </div>
      </div>

      {/* Metrics Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Source Files"
          value={repo.file_count}
          icon={<FileCode2 className="w-4 h-4 text-sky-400" />}
        />
        <MetricCard
          label="Extracted Symbols"
          value={repo.symbol_count}
          icon={<Boxes className="w-4 h-4 text-indigo-400" />}
        />
        <MetricCard
          label="Graph Edges"
          value={repo.edge_count}
          icon={<Share2 className="w-4 h-4 text-amber-400" />}
        />
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 space-y-1">
          <div className="text-xs text-zinc-400">Latest Indexing Run</div>
          {loadingMeta ? (
            <div className="h-5 w-32 bg-zinc-800 rounded animate-pulse" />
          ) : latestRun ? (
            <div className="space-y-0.5">
              <div className="text-sm font-semibold text-zinc-100 capitalize">
                {latestRun.status}
              </div>
              <div className="text-[11px] font-mono text-zinc-500">
                {latestRun.completed_at
                  ? new Date(latestRun.completed_at).toLocaleString()
                  : latestRun.started_at
                    ? `Started ${new Date(latestRun.started_at).toLocaleTimeString()}`
                    : "—"}
              </div>
            </div>
          ) : (
            <div className="text-sm text-zinc-500">No runs recorded</div>
          )}
        </div>
      </div>

      {/* Two-column lower section: Search + File Browser */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Hybrid Search Panel */}
        <section className="lg:col-span-7 rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-4">
          <div>
            <h3 className="text-sm font-semibold text-zinc-100">
              Code & Semantic Search
            </h3>
            <p className="text-xs text-zinc-400">
              Search extracted functions, classes, and modules across this repository.
            </p>
          </div>

          <form onSubmit={(e) => void handleSearch(e)} className="flex gap-2 flex-wrap">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-4 h-4 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. calculate_price, verify token, ShoppingCart..."
                disabled={repo.status !== "completed"}
                className="w-full rounded-lg border border-zinc-800 bg-zinc-950 pl-9 pr-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 disabled:opacity-50"
              />
            </div>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              disabled={repo.status !== "completed"}
              className="rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-200 focus:outline-none"
            >
              <option value="">All languages</option>
              <option value="python">Python</option>
              <option value="typescript">TypeScript</option>
              <option value="javascript">JavaScript</option>
            </select>
            <button
              type="submit"
              disabled={searching || repo.status !== "completed" || !query.trim()}
              className="rounded-lg bg-zinc-100 hover:bg-white disabled:opacity-40 text-zinc-950 px-4 py-2 text-sm font-semibold transition-colors cursor-pointer"
            >
              {searching ? "Searching..." : "Search"}
            </button>
          </form>

          {searchError && <ErrorBanner message={searchError} />}
          {searching && <LoadingSkeleton rows={3} />}

          {!searching && results !== null && (
            <div className="space-y-2.5 max-h-[420px] overflow-y-auto pr-1">
              {results.length === 0 ? (
                <p className="text-xs text-zinc-500 py-4 text-center">
                  No matching chunks found for "{query}".
                </p>
              ) : (
                results.map((r) => (
                  <button
                    key={r.chunk_id}
                    type="button"
                    onClick={() =>
                      onInspectSource({
                        filePath: r.file_path,
                        startLine: r.start_line,
                        endLine: r.end_line,
                        symbolId: r.symbol_id,
                      })
                    }
                    className="w-full text-left rounded-lg border border-zinc-800 bg-zinc-950 hover:border-indigo-500/50 p-3 space-y-1.5 transition-colors cursor-pointer"
                  >
                    <div className="flex items-center justify-between gap-2 text-xs">
                      <span className="font-mono text-indigo-300 truncate">
                        {r.file_path}:L{r.start_line}–L{r.end_line}
                      </span>
                      <span className="text-zinc-500 font-mono shrink-0">
                        {r.match_type} · {r.score.toFixed(3)}
                      </span>
                    </div>
                    <pre className="text-[11px] font-mono text-zinc-400 line-clamp-3 whitespace-pre-wrap break-all">
                      {r.source_text}
                    </pre>
                  </button>
                ))
              )}
            </div>
          )}
        </section>

        {/* Indexed Files List */}
        <section className="lg:col-span-5 rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-zinc-100">
              Indexed Files
            </h3>
            <span className="text-xs font-mono text-zinc-500">
              {files.length} files
            </span>
          </div>

          {loadingMeta ? (
            <LoadingSkeleton rows={5} />
          ) : files.length === 0 ? (
            <p className="text-xs text-zinc-500 py-6 text-center">
              No source files indexed yet.
            </p>
          ) : (
            <div className="max-h-[420px] overflow-y-auto divide-y divide-zinc-800/70 border border-zinc-800 rounded-lg bg-zinc-950">
              {files.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() =>
                    onInspectSource({
                      filePath: f.file_path,
                      startLine: 1,
                      endLine: Math.min(120, f.line_count || 120),
                      title: f.file_path,
                    })
                  }
                  className="w-full px-3 py-2 flex items-center justify-between gap-3 text-left hover:bg-zinc-900 transition-colors cursor-pointer"
                >
                  <span className="text-xs font-mono text-zinc-200 truncate">
                    {f.file_path}
                  </span>
                  <span className="text-[11px] font-mono text-zinc-500 shrink-0">
                    {f.language} · {f.line_count}L
                  </span>
                </button>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function MetricCard({
  label,
  value,
  icon,
}: {
  label: string;
  value: number;
  icon: React.ReactNode;
}) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 space-y-1.5">
      <div className="flex items-center justify-between text-xs text-zinc-400">
        <span>{label}</span>
        {icon}
      </div>
      <div className="text-2xl font-bold font-mono text-zinc-100">
        {value.toLocaleString()}
      </div>
    </div>
  );
}
