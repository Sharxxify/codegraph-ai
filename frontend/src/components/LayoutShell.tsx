import type { ReactNode } from "react";
import {
  Activity,
  Bot,
  Cpu,
  Database,
  FolderGit2,
  GitFork,
  LayoutDashboard,
  Network,
  RefreshCw,
} from "lucide-react";
import type { AppView, HealthResponse, Repository } from "../types/api";
import { StatusBadge } from "./StatusBadge";

interface LayoutShellProps {
  activeView: AppView;
  onNavigate: (view: AppView) => void;
  repositories: Repository[];
  selectedRepo: Repository | null;
  onSelectRepo: (repoId: string) => void;
  health: HealthResponse | null;
  healthError: string | null;
  onRefreshHealth: () => void;
  children: ReactNode;
}

const NAV_ITEMS: {
  id: AppView;
  label: string;
  icon: typeof LayoutDashboard;
}[] = [
  { id: "dashboard", label: "Dashboard", icon: LayoutDashboard },
  { id: "repositories", label: "Repositories", icon: FolderGit2 },
  { id: "graph", label: "Code Graph", icon: Network },
  { id: "assistant", label: "AI Assistant", icon: Bot },
  { id: "impact", label: "Change Impact", icon: GitFork },
  { id: "insights", label: "Arch Insights", icon: Activity },
];

export function LayoutShell({
  activeView,
  onNavigate,
  repositories,
  selectedRepo,
  onSelectRepo,
  health,
  healthError,
  onRefreshHealth,
  children,
}: LayoutShellProps) {
  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 flex flex-col lg:flex-row">
      {/* Sidebar */}
      <aside className="w-full lg:w-64 shrink-0 border-b lg:border-b-0 lg:border-r border-zinc-800/90 bg-zinc-950 flex flex-col">
        <div className="px-5 py-4 border-b border-zinc-800/90 flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-indigo-500/15 border border-indigo-500/40 flex items-center justify-center text-indigo-400">
            <Network className="w-4 h-4" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-tight text-zinc-100">
              CodeGraph AI
            </h1>
            <p className="text-[11px] text-zinc-500">
              GraphRAG & Impact Engine
            </p>
          </div>
        </div>

        <nav className="p-3 flex lg:flex-col gap-1 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeView === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onNavigate(item.id)}
                className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium whitespace-nowrap transition-colors cursor-pointer ${
                  active
                    ? "bg-indigo-500/15 text-indigo-300 border border-indigo-500/30"
                    : "text-zinc-400 hover:text-zinc-100 hover:bg-zinc-900 border border-transparent"
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        {/* System Health Footer */}
        <div className="mt-auto hidden lg:block p-4 border-t border-zinc-800/90 space-y-2.5 text-xs">
          <div className="flex items-center justify-between text-zinc-500">
            <span className="uppercase tracking-wider text-[10px] font-semibold">
              Local Stack
            </span>
            <button
              type="button"
              onClick={onRefreshHealth}
              title="Refresh service health"
              className="p-1 rounded hover:bg-zinc-800 text-zinc-400 hover:text-zinc-200 cursor-pointer"
            >
              <RefreshCw className="w-3 h-3" />
            </button>
          </div>

          {healthError ? (
            <div className="rounded-md border border-red-500/30 bg-red-500/10 px-2.5 py-2 text-red-300">
              Backend offline
            </div>
          ) : (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-zinc-300">
                <span className="inline-flex items-center gap-1.5 text-zinc-400">
                  <Database className="w-3.5 h-3.5" />
                  Database
                </span>
                <span
                  className={
                    health?.database === "ok"
                      ? "text-emerald-400"
                      : "text-red-400"
                  }
                >
                  {health?.database ?? "..."}
                </span>
              </div>
              <div className="flex items-center justify-between text-zinc-300">
                <span className="inline-flex items-center gap-1.5 text-zinc-400">
                  <Cpu className="w-3.5 h-3.5" />
                  Ollama
                </span>
                <span
                  className={
                    health?.ollama === "ok"
                      ? "text-emerald-400 font-mono"
                      : "text-amber-400"
                  }
                >
                  {health?.ollama === "ok" ? health.ollama_model : "unavailable"}
                </span>
              </div>
              <div className="flex items-center justify-between text-zinc-400 text-[11px]">
                <span>Embeddings</span>
                <span
                  className={
                    health?.embedding_available
                      ? "text-emerald-400 font-mono"
                      : "text-zinc-500"
                  }
                  title={
                    health?.embedding_available
                      ? `Semantic search active (${health.embedding_model})`
                      : `${health?.embedding_model ?? "nomic-embed-text"} not pulled; using lexical search`
                  }
                >
                  {health?.embedding_available
                    ? health.embedding_model
                    : "lexical fallback"}
                </span>
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top bar */}
        <header className="px-6 py-3.5 border-b border-zinc-800/90 bg-zinc-950/90 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3 flex-wrap">
            <label
              htmlFor="active-repo-select"
              className="text-xs uppercase tracking-wider text-zinc-500 font-semibold"
            >
              Active Repository
            </label>
            <select
              id="active-repo-select"
              value={selectedRepo?.id ?? ""}
              onChange={(e) => onSelectRepo(e.target.value)}
              className="rounded-lg border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-sm text-zinc-100 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 min-w-[220px]"
            >
              {repositories.length === 0 ? (
                <option value="">No repositories indexed</option>
              ) : (
                repositories.map((repo) => (
                  <option key={repo.id} value={repo.id}>
                    {repo.name} ({repo.status})
                  </option>
                ))
              )}
            </select>
            {selectedRepo && <StatusBadge status={selectedRepo.status} />}
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${
                healthError
                  ? "border-red-500/30 bg-red-500/10 text-red-300"
                  : health?.ollama === "ok"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : "border-amber-500/30 bg-amber-500/10 text-amber-300"
              }`}
            >
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  healthError
                    ? "bg-red-400"
                    : health?.ollama === "ok"
                      ? "bg-emerald-400"
                      : "bg-amber-400"
                }`}
              />
              {healthError
                ? "API Offline"
                : health?.ollama === "ok"
                  ? `LLM: ${health.ollama_model}`
                  : "Ollama Unavailable"}
            </span>
          </div>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
