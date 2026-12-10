import { useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  FileCode2,
  FlaskConical,
  GitFork,
  Network,
} from "lucide-react";
import { api } from "../services/api";
import type {
  FileItem,
  ImpactNode,
  ImpactResponse,
  Repository,
  SourceInspectionTarget,
  SymbolItem,
} from "../types/api";
import { SymbolTypeBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "../components/UiPrimitives";

interface ImpactPageProps {
  repo: Repository | null;
  initialSymbolId: string | null;
  onInspectSource: (target: SourceInspectionTarget) => void;
  onOpenInGraph: (symbolId: string) => void;
}

export function ImpactPage({
  repo,
  initialSymbolId,
  onInspectSource,
  onOpenInGraph,
}: ImpactPageProps) {
  const [mode, setMode] = useState<"symbol" | "file">("symbol");
  const [symbols, setSymbols] = useState<SymbolItem[]>([]);
  const [files, setFiles] = useState<FileItem[]>([]);
  const [symbolFilter, setSymbolFilter] = useState("");
  const [selectedSymbolId, setSelectedSymbolId] = useState(
    initialSymbolId ?? ""
  );
  const [selectedFilePath, setSelectedFilePath] = useState("");
  const [maxDepth, setMaxDepth] = useState(4);
  const [includeLlmSummary, setIncludeLlmSummary] = useState(true);

  const [report, setReport] = useState<ImpactResponse | null>(null);
  const [loadingTargets, setLoadingTargets] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!repo || repo.status !== "completed") return;
    let cancelled = false;
    setLoadingTargets(true);
    setReport(null);

    void (async () => {
      try {
        const [symRes, fileRes] = await Promise.all([
          api.listSymbols(repo.id, { page_size: 200 }),
          api.listFiles(repo.id),
        ]);
        if (cancelled) return;
        setSymbols(symRes.items);
        setFiles(fileRes.items);

        if (initialSymbolId && symRes.items.some((s) => s.id === initialSymbolId)) {
          setMode("symbol");
          setSelectedSymbolId(initialSymbolId);
        } else if (symRes.items.length > 0) {
          const nonMod = symRes.items.find((s) => s.symbol_type !== "module");
          setSelectedSymbolId(nonMod?.id ?? symRes.items[0].id);
        }
        if (fileRes.items.length > 0) {
          setSelectedFilePath(fileRes.items[0].file_path);
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Failed to load targets"
          );
        }
      } finally {
        if (!cancelled) setLoadingTargets(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [repo?.id, repo?.status, initialSymbolId]);

  // Auto-run when jumping in with initialSymbolId
  useEffect(() => {
    if (repo?.status === "completed" && initialSymbolId) {
      void runAnalysis({ symbol_id: initialSymbolId });
    }
  }, [repo?.id, initialSymbolId]);

  async function runAnalysis(override?: { symbol_id?: string; file_path?: string }) {
    if (!repo || repo.status !== "completed") return;
    setAnalyzing(true);
    setError(null);
    try {
      const payload = override ?? (
        mode === "symbol"
          ? { symbol_id: selectedSymbolId }
          : { file_path: selectedFilePath }
      );
      const res = await api.analyzeImpact(repo.id, {
        ...payload,
        max_depth: maxDepth,
        include_llm_summary: includeLlmSummary,
      });
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Impact analysis failed");
    } finally {
      setAnalyzing(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void runAnalysis();
  }

  if (!repo || repo.status !== "completed") {
    return (
      <EmptyState
        icon={<GitFork className="w-6 h-6" />}
        title="Change Impact Analysis Unavailable"
        description="Select a completed repository to analyze direct dependents, transitive dependents, dependency paths, and related tests."
      />
    );
  }

  const filteredSymbols = symbols.filter(
    (s) =>
      !symbolFilter.trim() ||
      s.qualified_name.toLowerCase().includes(symbolFilter.toLowerCase()) ||
      s.file_path.toLowerCase().includes(symbolFilter.toLowerCase())
  );

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div>
        <h2 className="text-xl font-bold text-zinc-100">
          Change Impact Analysis
        </h2>
        <p className="text-sm text-zinc-400">
          Inspect deterministic reverse dependencies before modifying a symbol or file.
        </p>
      </div>

      {/* Controls */}
      <form
        onSubmit={handleSubmit}
        className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-5 space-y-4"
      >
        <div className="flex flex-wrap items-center gap-3">
          <div className="inline-flex rounded-lg border border-zinc-800 bg-zinc-950 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setMode("symbol")}
              className={`rounded-md px-3 py-1.5 font-medium cursor-pointer ${
                mode === "symbol"
                  ? "bg-indigo-600 text-white"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              By Symbol
            </button>
            <button
              type="button"
              onClick={() => setMode("file")}
              className={`rounded-md px-3 py-1.5 font-medium cursor-pointer ${
                mode === "file"
                  ? "bg-indigo-600 text-white"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              By File
            </button>
          </div>

          <label className="inline-flex items-center gap-2 text-xs text-zinc-300">
            <span>Max depth:</span>
            <select
              value={maxDepth}
              onChange={(e) => setMaxDepth(Number(e.target.value))}
              className="rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
            >
              {[1, 2, 3, 4, 5, 6].map((d) => (
                <option key={d} value={d}>
                  {d} hops
                </option>
              ))}
            </select>
          </label>

          <label className="inline-flex items-center gap-2 text-xs text-zinc-300 cursor-pointer">
            <input
              type="checkbox"
              checked={includeLlmSummary}
              onChange={(e) => setIncludeLlmSummary(e.target.checked)}
              className="rounded border-zinc-700 bg-zinc-950"
            />
            Include Ollama Summary
          </label>
        </div>

        {loadingTargets ? (
          <LoadingSkeleton rows={1} />
        ) : mode === "symbol" ? (
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <input
              type="text"
              value={symbolFilter}
              onChange={(e) => setSymbolFilter(e.target.value)}
              placeholder="Filter symbols..."
              className="md:col-span-4 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600"
            />
            <select
              value={selectedSymbolId}
              onChange={(e) => setSelectedSymbolId(e.target.value)}
              className="md:col-span-6 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm font-mono text-zinc-100"
            >
              {filteredSymbols.map((s) => (
                <option key={s.id} value={s.id}>
                  [{s.symbol_type}] {s.qualified_name} — {s.file_path}
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={analyzing || !selectedSymbolId}
              className="md:col-span-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 py-2 text-sm font-semibold text-white cursor-pointer"
            >
              {analyzing ? "Analyzing..." : "Analyze"}
            </button>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <select
              value={selectedFilePath}
              onChange={(e) => setSelectedFilePath(e.target.value)}
              className="md:col-span-10 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm font-mono text-zinc-100"
            >
              {files.map((f) => (
                <option key={f.id} value={f.file_path}>
                  {f.file_path} ({f.language})
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={analyzing || !selectedFilePath}
              className="md:col-span-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 py-2 text-sm font-semibold text-white cursor-pointer"
            >
              {analyzing ? "Analyzing..." : "Analyze"}
            </button>
          </div>
        )}
      </form>

      {error && <ErrorBanner message={error} />}
      {analyzing && <LoadingSkeleton rows={4} />}

      {report && !analyzing && (
        <div className="space-y-5">
          {/* Disclaimer Banner */}
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200 flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
            <span>
              <strong>Potential Impact Report:</strong> Results reflect statically resolved dependencies (`CALLS`, `IMPORTS`, `INHERITS`) and do not account for runtime reflection or dynamic dispatch.
            </span>
          </div>

          {/* Summary KPIs */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <SummaryStat label="Target" value={report.target_name} mono />
            <SummaryStat
              label="Direct Dependents"
              value={String(report.direct_dependents.length)}
            />
            <SummaryStat
              label="Transitive Dependents"
              value={String(report.transitive_dependents.length)}
            />
            <SummaryStat
              label="Related Tests"
              value={`${report.related_tests.length}${
                report.cycles_detected ? " · Cycle detected" : ""
              }`}
            />
          </div>

          {report.llm_summary && (
            <div className="rounded-xl border border-indigo-500/30 bg-indigo-500/5 p-4 space-y-1.5">
              <div className="text-xs font-semibold uppercase tracking-wider text-indigo-300">
                AI Impact Summary (Grounded in Graph Data)
              </div>
              <p className="text-sm text-zinc-200 whitespace-pre-wrap leading-relaxed">
                {report.llm_summary}
              </p>
            </div>
          )}

          {/* Direct & Transitive Tables */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <DependentListCard
              title="Direct Dependents (1 hop)"
              nodes={report.direct_dependents}
              onInspectSource={onInspectSource}
              onOpenInGraph={onOpenInGraph}
            />
            <DependentListCard
              title="Transitive Dependents (2+ hops)"
              nodes={report.transitive_dependents}
              onInspectSource={onInspectSource}
              onOpenInGraph={onOpenInGraph}
            />
          </div>

          {/* Dependency Paths */}
          {report.dependency_path_nodes.length > 0 && (
            <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 space-y-3">
              <h3 className="text-sm font-semibold text-zinc-100">
                Dependency Chains (Target → Affected Symbols)
              </h3>
              <div className="space-y-2">
                {report.dependency_path_nodes.map((chain, idx) => (
                  <div
                    key={idx}
                    className="flex flex-wrap items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-xs font-mono"
                  >
                    {chain.map((node, hopIdx) => (
                      <span
                        key={`${node.id}-${hopIdx}`}
                        className="inline-flex items-center gap-1.5"
                      >
                        <button
                          type="button"
                          onClick={() => onOpenInGraph(node.id)}
                          className="text-indigo-300 hover:underline cursor-pointer"
                          title={node.file_path}
                        >
                          {node.qualified_name}
                        </button>
                        {hopIdx < chain.length - 1 && (
                          <ArrowRight className="w-3 h-3 text-zinc-500" />
                        )}
                      </span>
                    ))}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Related Tests */}
          <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 space-y-2.5">
            <div className="flex items-center gap-2 text-sm font-semibold text-zinc-100">
              <FlaskConical className="w-4 h-4 text-emerald-400" />
              Related Tests ({report.related_tests.length})
            </div>
            {report.related_tests.length === 0 ? (
              <p className="text-xs text-zinc-500">
                No statically linked tests found for this target.
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {report.related_tests.map((t, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() =>
                      onInspectSource({
                        filePath: t.source.file_path,
                        startLine: t.source.start_line,
                        endLine: t.source.end_line,
                        symbolId: t.source.id,
                      })
                    }
                    className="text-left rounded-lg border border-zinc-800 bg-zinc-950 hover:border-emerald-500/40 p-3 space-y-1 cursor-pointer"
                  >
                    <div className="text-xs font-mono text-emerald-300">
                      {t.source.qualified_name}
                    </div>
                    <div className="text-[11px] font-mono text-zinc-500">
                      {t.source.file_path}:L{t.source.start_line}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}

function SummaryStat({
  label,
  value,
  mono = false,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 space-y-1">
      <div className="text-xs text-zinc-400">{label}</div>
      <div
        className={`text-lg font-bold text-zinc-100 truncate ${
          mono ? "font-mono text-sm pt-1" : ""
        }`}
        title={value}
      >
        {value}
      </div>
    </div>
  );
}

function DependentListCard({
  title,
  nodes,
  onInspectSource,
  onOpenInGraph,
}: {
  title: string;
  nodes: ImpactNode[];
  onInspectSource: (target: SourceInspectionTarget) => void;
  onOpenInGraph: (symbolId: string) => void;
}) {
  return (
    <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-4 space-y-3">
      <h3 className="text-sm font-semibold text-zinc-100">
        {title} ({nodes.length})
      </h3>
      {nodes.length === 0 ? (
        <p className="text-xs text-zinc-500 py-4 text-center">None detected</p>
      ) : (
        <div className="space-y-2 max-h-[380px] overflow-y-auto pr-1">
          {nodes.map((node) => (
            <div
              key={node.symbol_id}
              className="rounded-lg border border-zinc-800 bg-zinc-950 p-3 flex items-start justify-between gap-3"
            >
              <div className="min-w-0 space-y-1">
                <div className="flex items-center gap-2 flex-wrap">
                  <SymbolTypeBadge
                    symbolType={node.symbol_type}
                    isTest={node.is_test}
                  />
                  <span className="text-xs font-mono font-semibold text-zinc-100 truncate">
                    {node.qualified_name}
                  </span>
                </div>
                <div className="text-[11px] font-mono text-zinc-500">
                  {node.file_path}:L{node.start_line}–L{node.end_line} ·{" "}
                  <span className="text-indigo-300">
                    {node.relationship_path.join(" → ")} (depth {node.depth})
                  </span>
                </div>
              </div>
              <div className="flex items-center gap-1 shrink-0">
                <button
                  type="button"
                  title="Inspect source"
                  onClick={() =>
                    onInspectSource({
                      filePath: node.file_path,
                      startLine: node.start_line,
                      endLine: node.end_line,
                      symbolId: node.symbol_id,
                    })
                  }
                  className="p-1.5 rounded border border-zinc-800 hover:bg-zinc-800 text-zinc-400 hover:text-zinc-100 cursor-pointer"
                >
                  <FileCode2 className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  title="Explore in Graph"
                  onClick={() => onOpenInGraph(node.symbol_id)}
                  className="p-1.5 rounded border border-zinc-800 hover:bg-zinc-800 text-zinc-400 hover:text-zinc-100 cursor-pointer"
                >
                  <Network className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
