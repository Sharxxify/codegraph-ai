import { useEffect, useState } from "react";
import {
  FileCode2,
  GitFork,
  Network,
  X,
  ArrowUpRight,
} from "lucide-react";
import { api } from "../services/api";
import type {
  SourceInspectionTarget,
  SourceSnippetResponse,
  SymbolDetailResponse,
} from "../types/api";
import { SymbolTypeBadge } from "./StatusBadge";
import { ErrorBanner, LoadingSkeleton } from "./UiPrimitives";

interface SourceInspectorDrawerProps {
  repoId: string | null;
  target: SourceInspectionTarget | null;
  onClose: () => void;
  onOpenInGraph: (symbolId: string) => void;
  onAnalyzeImpact: (symbolId: string) => void;
}

export function SourceInspectorDrawer({
  repoId,
  target,
  onClose,
  onOpenInGraph,
  onAnalyzeImpact,
}: SourceInspectorDrawerProps) {
  const [sourceData, setSourceData] = useState<SourceSnippetResponse | null>(
    null
  );
  const [symbolDetail, setSymbolDetail] = useState<SymbolDetailResponse | null>(
    null
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!repoId || !target) return;
    let cancelled = false;

    setLoading(true);
    setError(null);
    setSourceData(null);
    setSymbolDetail(null);

    const reqStart = Math.max(1, (target.startLine ?? 1) - 15);
    const reqEnd = (target.endLine ?? target.startLine ?? 40) + 30;

    void (async () => {
      try {
        const [srcRes, symRes] = await Promise.all([
          api
            .getSourceSnippet(repoId, target.filePath, reqStart, reqEnd)
            .catch(() => null),
          target.symbolId
            ? api.getSymbolDetail(repoId, target.symbolId).catch(() => null)
            : Promise.resolve(null),
        ]);

        if (cancelled) return;
        if (!srcRes && !symRes) {
          setError(
            `Unable to load source for ${target.filePath}. Make sure the repository workspace exists.`
          );
        } else {
          setSourceData(srcRes);
          setSymbolDetail(symRes);
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load source");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [repoId, target]);

  if (!target) return null;

  const highlightStart = target.startLine ?? symbolDetail?.start_line ?? 1;
  const highlightEnd = target.endLine ?? symbolDetail?.end_line ?? highlightStart;

  const codeContent =
    sourceData?.content ?? symbolDetail?.source_snippet ?? "";
  const codeLines = codeContent.split(/\r?\n/);
  const baseLine = sourceData
    ? sourceData.start_line
    : symbolDetail?.start_line ?? 1;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-[1px]"
      role="dialog"
      aria-modal="true"
      aria-label="Source Code Inspector"
    >
      <div className="w-full max-w-2xl bg-zinc-950 border-l border-zinc-800 h-full flex flex-col shadow-2xl">
        {/* Header */}
        <div className="px-5 py-4 border-b border-zinc-800 flex items-start justify-between gap-4 bg-zinc-900/60">
          <div className="min-w-0 space-y-1">
            <div className="flex items-center gap-2 text-xs text-zinc-400 font-mono">
              <FileCode2 className="w-4 h-4 text-indigo-400 shrink-0" />
              <span className="truncate">{target.filePath}</span>
              <span className="text-zinc-500">
                L{highlightStart}–L{highlightEnd}
              </span>
            </div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-base font-semibold text-zinc-100 truncate">
                {symbolDetail?.qualified_name ?? target.title ?? target.filePath}
              </h2>
              {symbolDetail && (
                <SymbolTypeBadge
                  symbolType={symbolDetail.symbol_type}
                  isTest={symbolDetail.is_test}
                />
              )}
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close source inspector"
            className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Action bar when symbolId exists */}
        {target.symbolId && (
          <div className="px-5 py-2.5 border-b border-zinc-800/80 bg-zinc-900/30 flex items-center gap-2 flex-wrap">
            <button
              type="button"
              onClick={() => {
                onOpenInGraph(target.symbolId!);
                onClose();
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-zinc-800/80 hover:bg-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-100 transition-colors cursor-pointer"
            >
              <Network className="w-3.5 h-3.5 text-indigo-400" />
              Explore in Graph
            </button>
            <button
              type="button"
              onClick={() => {
                onAnalyzeImpact(target.symbolId!);
                onClose();
              }}
              className="inline-flex items-center gap-1.5 rounded-md border border-zinc-700 bg-zinc-800/80 hover:bg-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-100 transition-colors cursor-pointer"
            >
              <GitFork className="w-3.5 h-3.5 text-amber-400" />
              Analyze Change Impact
            </button>
          </div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {loading && <LoadingSkeleton rows={6} />}
          {error && <ErrorBanner message={error} />}

          {!loading && !error && (
            <>
              {symbolDetail?.docstring && (
                <div className="rounded-lg border border-zinc-800 bg-zinc-900/50 p-3 text-xs text-zinc-300">
                  <div className="text-[11px] uppercase tracking-wider text-zinc-500 mb-1">
                    Documentation
                  </div>
                  <p className="whitespace-pre-wrap">{symbolDetail.docstring}</p>
                </div>
              )}

              {/* Code lines */}
              <div className="rounded-lg border border-zinc-800 bg-zinc-950 overflow-hidden">
                <div className="px-3 py-2 border-b border-zinc-800 bg-zinc-900/80 flex items-center justify-between text-xs text-zinc-400 font-mono">
                  <span>{target.filePath}</span>
                  {sourceData && (
                    <span>
                      Lines {sourceData.start_line}–{sourceData.end_line} of{" "}
                      {sourceData.total_lines}
                    </span>
                  )}
                </div>
                <div className="overflow-x-auto py-2 text-xs font-mono leading-5">
                  {codeLines.map((lineText, idx) => {
                    const lineNum = baseLine + idx;
                    const highlighted =
                      lineNum >= highlightStart && lineNum <= highlightEnd;
                    return (
                      <div
                        key={lineNum}
                        className={`flex px-3 ${
                          highlighted
                            ? "bg-indigo-500/15 border-l-2 border-indigo-400"
                            : "hover:bg-zinc-900/60"
                        }`}
                      >
                        <span className="w-11 shrink-0 select-none text-right pr-4 text-zinc-600">
                          {lineNum}
                        </span>
                        <pre className="whitespace-pre text-zinc-200">
                          {lineText || " "}
                        </pre>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Direct Graph Neighbors */}
              {symbolDetail && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <NeighborList
                    title="Callers"
                    items={symbolDetail.callers.map((c) => c.source)}
                    onSelect={(sym) => {
                      onOpenInGraph(sym.id);
                      onClose();
                    }}
                  />
                  <NeighborList
                    title="Callees"
                    items={symbolDetail.callees.map((c) => c.target)}
                    onSelect={(sym) => {
                      onOpenInGraph(sym.id);
                      onClose();
                    }}
                  />
                  <NeighborList
                    title="Related Tests"
                    items={symbolDetail.related_tests.map((c) => c.source)}
                    onSelect={(sym) => {
                      onOpenInGraph(sym.id);
                      onClose();
                    }}
                  />
                  <NeighborList
                    title="Importers"
                    items={symbolDetail.importers.map((c) => c.source)}
                    onSelect={(sym) => {
                      onOpenInGraph(sym.id);
                      onClose();
                    }}
                  />
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function NeighborList({
  title,
  items,
  onSelect,
}: {
  title: string;
  items: { id: string; qualified_name: string; file_path: string }[];
  onSelect: (sym: { id: string }) => void;
}) {
  return (
    <div className="rounded-lg border border-zinc-800 bg-zinc-900/40 p-3">
      <div className="text-xs font-medium text-zinc-400 mb-2 flex items-center justify-between">
        <span>{title}</span>
        <span className="text-zinc-500">{items.length}</span>
      </div>
      {items.length === 0 ? (
        <p className="text-xs text-zinc-600">None detected</p>
      ) : (
        <ul className="space-y-1.5">
          {items.slice(0, 6).map((item) => (
            <li key={item.id}>
              <button
                type="button"
                onClick={() => onSelect(item)}
                className="w-full text-left flex items-center justify-between gap-2 rounded px-2 py-1 text-xs text-zinc-200 hover:bg-zinc-800 transition-colors cursor-pointer"
              >
                <span className="font-mono truncate">{item.qualified_name}</span>
                <ArrowUpRight className="w-3 h-3 text-zinc-500 shrink-0" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
