import { useEffect, useState } from "react";
import {
  Activity,
  ArrowRight,
  CheckCircle2,
  Info,
  RefreshCw,
  Repeat,
} from "lucide-react";
import { api } from "../services/api";
import type {
  InsightsResponse,
  Repository,
  SourceInspectionTarget,
} from "../types/api";
import { SymbolTypeBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "../components/UiPrimitives";

interface InsightsPageProps {
  repo: Repository | null;
  onInspectSource: (target: SourceInspectionTarget) => void;
  onOpenInGraph: (symbolId: string) => void;
}

export function InsightsPage({
  repo,
  onInspectSource,
  onOpenInGraph,
}: InsightsPageProps) {
  const [insights, setInsights] = useState<InsightsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    if (!repo || repo.status !== "completed") return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.getInsights(repo.id);
      setInsights(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load architecture insights"
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [repo?.id, repo?.status]);

  if (!repo || repo.status !== "completed") {
    return (
      <EmptyState
        icon={<Activity className="w-6 h-6" />}
        title="Architecture Insights Unavailable"
        description="Select a completed repository to inspect circular module dependencies, coupling degrees, dependency clusters, and isolated symbols."
      />
    );
  }

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-100">
            Architecture Insights
          </h2>
          <p className="text-sm text-zinc-400">
            Structural graph metrics derived strictly from static AST and dependency analysis.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-900 hover:bg-zinc-800 px-3 py-1.5 text-xs text-zinc-200 cursor-pointer"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void load()} />}
      {loading && <LoadingSkeleton rows={5} />}

      {insights && !loading && (
        <div className="space-y-6">
          {/* Coupling Summary */}
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 text-sm text-zinc-200">
            {insights.coupling_summary}
          </div>

          {/* Circular Module Dependencies */}
          <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
              <Repeat className="w-4 h-4 text-amber-400" />
              Circular Module Dependencies ({insights.circular_module_dependencies.length})
            </div>

            {insights.circular_module_dependencies.length === 0 ? (
              <div className="flex items-center gap-2 text-xs text-emerald-400 bg-emerald-500/10 border border-emerald-500/30 rounded-lg px-3 py-2.5">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                No circular module import cycles detected.
              </div>
            ) : (
              <div className="space-y-2">
                {insights.circular_module_dependencies.map((cycle, idx) => (
                  <div
                    key={idx}
                    className="flex flex-wrap items-center gap-1.5 rounded-lg border border-amber-500/30 bg-zinc-950 px-3 py-2 text-xs font-mono"
                  >
                    {[...cycle, cycle[0]].map((node, i) => (
                      <span
                        key={`${node.id}-${i}`}
                        className="inline-flex items-center gap-1.5"
                      >
                        <button
                          type="button"
                          onClick={() => onOpenInGraph(node.id)}
                          className="text-amber-300 hover:underline cursor-pointer"
                        >
                          {node.file_path}
                        </button>
                        {i < cycle.length && (
                          <ArrowRight className="w-3 h-3 text-zinc-500" />
                        )}
                      </span>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Highly Connected Symbols */}
          <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 overflow-hidden">
            <div className="px-5 py-3.5 border-b border-zinc-800">
              <h3 className="text-sm font-semibold text-zinc-100">
                Highly Connected Symbols (Top {insights.highly_connected.length})
              </h3>
            </div>
            {insights.highly_connected.length === 0 ? (
              <p className="p-5 text-xs text-zinc-500">No symbols found.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-zinc-950 text-zinc-500 uppercase border-b border-zinc-800">
                    <tr>
                      <th className="px-5 py-2.5">Symbol</th>
                      <th className="px-4 py-2.5">Type</th>
                      <th className="px-4 py-2.5">File</th>
                      <th className="px-4 py-2.5">In</th>
                      <th className="px-4 py-2.5">Out</th>
                      <th className="px-4 py-2.5">Total Degree</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-zinc-800/70">
                    {insights.highly_connected.map((node) => (
                      <tr key={node.id} className="hover:bg-zinc-900/60">
                        <td className="px-5 py-2.5 font-mono">
                          <button
                            type="button"
                            onClick={() => onOpenInGraph(node.id)}
                            className="text-indigo-300 hover:underline cursor-pointer"
                          >
                            {node.qualified_name}
                          </button>
                        </td>
                        <td className="px-4 py-2.5">
                          <SymbolTypeBadge
                            symbolType={node.symbol_type}
                            isTest={node.is_test}
                          />
                        </td>
                        <td className="px-4 py-2.5 font-mono text-zinc-400">
                          <button
                            type="button"
                            onClick={() =>
                              onInspectSource({
                                filePath: node.file_path,
                                startLine: node.start_line,
                                endLine: node.end_line,
                                symbolId: node.id,
                              })
                            }
                            className="hover:text-zinc-200 cursor-pointer"
                          >
                            {node.file_path}:L{node.start_line}
                          </button>
                        </td>
                        <td className="px-4 py-2.5 font-mono text-zinc-300">
                          {node.in_degree}
                        </td>
                        <td className="px-4 py-2.5 font-mono text-zinc-300">
                          {node.out_degree}
                        </td>
                        <td className="px-4 py-2.5 font-mono font-semibold text-zinc-100">
                          {node.total_degree}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* Clusters & Isolated Nodes */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-3">
              <h3 className="text-sm font-semibold text-zinc-100">
                Dependency Clusters ({insights.dependency_clusters.length})
              </h3>
              {insights.dependency_clusters.length === 0 ? (
                <p className="text-xs text-zinc-500">
                  No multi-node clusters detected.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {insights.dependency_clusters.map((cluster, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-zinc-800 bg-zinc-950 p-3 space-y-1.5"
                    >
                      <div className="text-xs font-semibold text-zinc-200">
                        Cluster #{idx + 1} · {cluster.size} symbols
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {cluster.sample_nodes.slice(0, 8).map((n) => (
                          <button
                            key={n.id}
                            type="button"
                            onClick={() => onOpenInGraph(n.id)}
                            className="rounded border border-zinc-800 bg-zinc-900 hover:border-indigo-500/40 px-2 py-0.5 text-[11px] font-mono text-zinc-300 cursor-pointer"
                          >
                            {n.qualified_name}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-5 space-y-3">
              <h3 className="text-sm font-semibold text-zinc-100">
                Isolated Symbols ({insights.isolated_nodes.length})
              </h3>
              {insights.isolated_nodes.length === 0 ? (
                <p className="text-xs text-zinc-500">No isolated symbols.</p>
              ) : (
                <div className="max-h-[280px] overflow-y-auto space-y-1.5 pr-1">
                  {insights.isolated_nodes.map((node) => (
                    <button
                      key={node.id}
                      type="button"
                      onClick={() =>
                        onInspectSource({
                          filePath: node.file_path,
                          startLine: node.start_line,
                          endLine: node.end_line,
                          symbolId: node.id,
                        })
                      }
                      className="w-full text-left rounded-lg border border-zinc-800 bg-zinc-950 hover:border-zinc-600 px-3 py-2 flex items-center justify-between gap-3 cursor-pointer"
                    >
                      <span className="text-xs font-mono text-zinc-200 truncate">
                        {node.qualified_name}
                      </span>
                      <span className="text-[11px] font-mono text-zinc-500 shrink-0">
                        {node.file_path}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Metrics Explanation */}
          <section className="rounded-xl border border-zinc-800 bg-zinc-900/30 p-5 space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
              <Info className="w-4 h-4 text-sky-400" />
              How Metrics Are Calculated
            </div>
            <dl className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
              {Object.entries(insights.metrics_explanation).map(
                ([key, desc]) => (
                  <div
                    key={key}
                    className="rounded-lg border border-zinc-800/80 bg-zinc-950 p-3 space-y-1"
                  >
                    <dt className="font-mono font-semibold text-zinc-200">
                      {key}
                    </dt>
                    <dd className="text-zinc-400 leading-relaxed">{desc}</dd>
                  </div>
                )
              )}
            </dl>
          </section>
        </div>
      )}
    </div>
  );
}
