import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Edge,
  type NodeMouseHandler,
} from "@xyflow/react";
import {
  Crosshair,
  FileCode2,
  GitFork,
  Network,
  RotateCcw,
  Search,
} from "lucide-react";
import { api } from "../services/api";
import type {
  GraphResponse,
  Repository,
  SourceInspectionTarget,
  SymbolDetailResponse,
} from "../types/api";
import { SymbolTypeBadge } from "../components/StatusBadge";
import { EmptyState, ErrorBanner, LoadingSkeleton } from "../components/UiPrimitives";
import { GraphNodeCard, type CodeGraphFlowNode } from "../features/graph/GraphNodeCard";
import { buildFlowElements } from "../features/graph/graphLayout";

interface GraphPageProps {
  repo: Repository | null;
  focusedSymbolId: string | null;
  onFocusSymbolChange: (symbolId: string | null) => void;
  onInspectSource: (target: SourceInspectionTarget) => void;
  onAnalyzeImpact: (symbolId: string) => void;
}

const ALL_NODE_TYPES = ["module", "class", "function", "method"];
const ALL_EDGE_TYPES = [
  "CALLS",
  "IMPORTS",
  "INHERITS",
  "CONTAINS",
  "EXPORTS",
  "TESTS",
];

const nodeTypes = { codeSymbol: GraphNodeCard };

export function GraphPage({
  repo,
  focusedSymbolId,
  onFocusSymbolChange,
  onInspectSource,
  onAnalyzeImpact,
}: GraphPageProps) {
  const [graphData, setGraphData] = useState<GraphResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [searchTerm, setSearchTerm] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [depth, setDepth] = useState(1);
  const [selectedNodeTypes, setSelectedNodeTypes] = useState<string[]>([
    "module",
    "class",
    "function",
    "method",
  ]);
  const [selectedEdgeTypes, setSelectedEdgeTypes] = useState<string[]>([
    "CALLS",
    "IMPORTS",
    "INHERITS",
    "TESTS",
  ]);

  const [selectedSymbolId, setSelectedSymbolId] = useState<string | null>(
    focusedSymbolId
  );
  const [symbolDetail, setSymbolDetail] = useState<SymbolDetailResponse | null>(
    null
  );
  const [loadingDetail, setLoadingDetail] = useState(false);

  const fetchGraph = useCallback(async () => {
    if (!repo || repo.status !== "completed") return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getGraph(repo.id, {
        center_symbol_id: focusedSymbolId ?? undefined,
        depth,
        symbol_types: selectedNodeTypes,
        relationship_types: selectedEdgeTypes,
        search: appliedSearch || undefined,
        max_nodes: 120,
      });
      setGraphData(res);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load code graph"
      );
    } finally {
      setLoading(false);
    }
  }, [
    repo?.id,
    repo?.status,
    focusedSymbolId,
    depth,
    selectedNodeTypes,
    selectedEdgeTypes,
    appliedSearch,
  ]);

  useEffect(() => {
    void fetchGraph();
  }, [fetchGraph]);

  useEffect(() => {
    if (focusedSymbolId) {
      setSelectedSymbolId(focusedSymbolId);
    }
  }, [focusedSymbolId]);

  useEffect(() => {
    if (!repo || !selectedSymbolId || repo.status !== "completed") {
      setSymbolDetail(null);
      return;
    }
    let cancelled = false;
    setLoadingDetail(true);
    void (async () => {
      try {
        const detail = await api.getSymbolDetail(repo.id, selectedSymbolId);
        if (!cancelled) setSymbolDetail(detail);
      } catch {
        if (!cancelled) setSymbolDetail(null);
      } finally {
        if (!cancelled) setLoadingDetail(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [repo?.id, repo?.status, selectedSymbolId]);

  const [nodes, setNodes, onNodesChange] = useNodesState<CodeGraphFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);

  useEffect(() => {
    if (!graphData) {
      setNodes([]);
      setEdges([]);
      return;
    }
    const { flowNodes, flowEdges } = buildFlowElements(
      graphData.nodes,
      graphData.edges,
      focusedSymbolId
    );
    setNodes(flowNodes);
    setEdges(flowEdges);
  }, [graphData, focusedSymbolId, setNodes, setEdges]);

  const onNodeClick: NodeMouseHandler<CodeGraphFlowNode> = (_e, node) => {
    setSelectedSymbolId(node.id);
  };

  function toggleItem(list: string[], value: string, setter: (v: string[]) => void) {
    if (list.includes(value)) {
      if (list.length > 1) setter(list.filter((x) => x !== value));
    } else {
      setter([...list, value]);
    }
  }

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    onFocusSymbolChange(null);
    setAppliedSearch(searchTerm.trim());
  }

  if (!repo || repo.status !== "completed") {
    return (
      <EmptyState
        icon={<Network className="w-6 h-6" />}
        title="Code Graph Unavailable"
        description="Select a completed repository to explore extracted symbols, imports, function calls, inheritance, and test edges."
      />
    );
  }

  return (
    <div className="h-[calc(100vh-118px)] flex flex-col gap-3">
      {/* Controls & Filters */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <form onSubmit={handleSearchSubmit} className="flex items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 text-zinc-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search symbol name..."
                className="rounded-lg border border-zinc-800 bg-zinc-950 pl-8 pr-3 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 w-56"
              />
            </div>
            <button
              type="submit"
              className="rounded-lg bg-zinc-800 hover:bg-zinc-700 px-3 py-1.5 text-xs font-medium text-zinc-100 cursor-pointer"
            >
              Filter
            </button>
            {(appliedSearch || focusedSymbolId) && (
              <button
                type="button"
                onClick={() => {
                  setSearchTerm("");
                  setAppliedSearch("");
                  onFocusSymbolChange(null);
                }}
                className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 px-2.5 py-1.5 text-xs text-zinc-300 hover:bg-zinc-800 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                Reset
              </button>
            )}
          </form>

          <div className="flex items-center gap-3 text-xs text-zinc-400">
            {focusedSymbolId && (
              <label className="inline-flex items-center gap-1.5">
                <span>Neighborhood depth:</span>
                <select
                  value={depth}
                  onChange={(e) => setDepth(Number(e.target.value))}
                  className="rounded border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs text-zinc-100"
                >
                  <option value={1}>1 hop</option>
                  <option value={2}>2 hops</option>
                  <option value={3}>3 hops</option>
                </select>
              </label>
            )}
            {graphData && (
              <span className="font-mono text-[11px] text-zinc-400">
                Showing {graphData.nodes.length}/{graphData.total_nodes} nodes ·{" "}
                {graphData.edges.length}/{graphData.total_edges} edges
              </span>
            )}
          </div>
        </div>

        {/* Node & Edge type toggles */}
        <div className="flex flex-wrap items-center gap-4 text-[11px]">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-zinc-500 uppercase tracking-wider font-semibold mr-1">
              Nodes:
            </span>
            {ALL_NODE_TYPES.map((nt) => {
              const active = selectedNodeTypes.includes(nt);
              return (
                <button
                  key={nt}
                  type="button"
                  onClick={() =>
                    toggleItem(selectedNodeTypes, nt, setSelectedNodeTypes)
                  }
                  className={`rounded px-2 py-0.5 font-mono uppercase border transition-colors cursor-pointer ${
                    active
                      ? "border-indigo-500/50 bg-indigo-500/15 text-indigo-300"
                      : "border-zinc-800 bg-zinc-950 text-zinc-500"
                  }`}
                >
                  {nt}
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-zinc-500 uppercase tracking-wider font-semibold mr-1">
              Edges:
            </span>
            {ALL_EDGE_TYPES.map((et) => {
              const active = selectedEdgeTypes.includes(et);
              return (
                <button
                  key={et}
                  type="button"
                  onClick={() =>
                    toggleItem(selectedEdgeTypes, et, setSelectedEdgeTypes)
                  }
                  className={`rounded px-2 py-0.5 font-mono uppercase border transition-colors cursor-pointer ${
                    active
                      ? "border-sky-500/50 bg-sky-500/15 text-sky-300"
                      : "border-zinc-800 bg-zinc-950 text-zinc-500"
                  }`}
                >
                  {et}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void fetchGraph()} />}

      {/* Main Canvas + Details Split */}
      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 gap-3">
        {/* React Flow Canvas */}
        <div className="lg:col-span-8 xl:col-span-9 rounded-xl border border-zinc-800 bg-zinc-950 relative overflow-hidden min-h-[420px]">
          {loading ? (
            <div className="p-6">
              <LoadingSkeleton rows={6} />
            </div>
          ) : nodes.length === 0 ? (
            <div className="h-full flex items-center justify-center p-6 text-sm text-zinc-500">
              No symbols match the current graph filters.
            </div>
          ) : (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={onNodeClick}
              fitView
              minZoom={0.15}
              maxZoom={2}
            >
              <Background color="#27272a" gap={20} size={1} />
              <Controls />
              <MiniMap nodeColor="#6366f1" maskColor="rgba(9, 9, 11, 0.75)" />
            </ReactFlow>
          )}
        </div>

        {/* Symbol Details Panel */}
        <aside className="lg:col-span-4 xl:col-span-3 rounded-xl border border-zinc-800 bg-zinc-900/50 p-4 overflow-y-auto flex flex-col gap-4">
          {!selectedSymbolId ? (
            <div className="text-xs text-zinc-500 my-auto text-center py-8">
              Click any node in the graph to inspect its location, relationships, and source code.
            </div>
          ) : loadingDetail ? (
            <LoadingSkeleton rows={4} />
          ) : !symbolDetail ? (
            <div className="text-xs text-zinc-500">
              Symbol details unavailable.
            </div>
          ) : (
            <>
              <div className="space-y-1.5 border-b border-zinc-800 pb-3">
                <SymbolTypeBadge
                  symbolType={symbolDetail.symbol_type}
                  isTest={symbolDetail.is_test}
                />
                <h3 className="text-sm font-bold font-mono text-zinc-100 break-words pt-1">
                  {symbolDetail.qualified_name}
                </h3>
                <p className="text-xs font-mono text-zinc-400 break-all">
                  {symbolDetail.file_path}:L{symbolDetail.start_line}–L
                  {symbolDetail.end_line}
                </p>
              </div>

              {/* Actions */}
              <div className="grid grid-cols-1 gap-2">
                <button
                  type="button"
                  onClick={() => onFocusSymbolChange(symbolDetail.id)}
                  className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white transition-colors cursor-pointer"
                >
                  <Crosshair className="w-3.5 h-3.5" />
                  Expand Neighborhood Here
                </button>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      onInspectSource({
                        filePath: symbolDetail.file_path,
                        startLine: symbolDetail.start_line,
                        endLine: symbolDetail.end_line,
                        symbolId: symbolDetail.id,
                      })
                    }
                    className="inline-flex items-center justify-center gap-1 rounded-lg border border-zinc-700 bg-zinc-800 hover:bg-zinc-700 px-2.5 py-1.5 text-xs font-medium text-zinc-100 cursor-pointer"
                  >
                    <FileCode2 className="w-3.5 h-3.5 text-sky-400" />
                    View Code
                  </button>
                  <button
                    type="button"
                    onClick={() => onAnalyzeImpact(symbolDetail.id)}
                    className="inline-flex items-center justify-center gap-1 rounded-lg border border-zinc-700 bg-zinc-800 hover:bg-zinc-700 px-2.5 py-1.5 text-xs font-medium text-zinc-100 cursor-pointer"
                  >
                    <GitFork className="w-3.5 h-3.5 text-amber-400" />
                    Impact
                  </button>
                </div>
              </div>

              {symbolDetail.docstring && (
                <div className="text-xs text-zinc-300 bg-zinc-950 border border-zinc-800 rounded-lg p-2.5">
                  {symbolDetail.docstring}
                </div>
              )}

              {symbolDetail.source_snippet && (
                <div className="rounded-lg border border-zinc-800 bg-zinc-950 p-2.5 overflow-x-auto">
                  <pre className="text-[11px] font-mono text-zinc-300 whitespace-pre">
                    {symbolDetail.source_snippet.slice(0, 600)}
                  </pre>
                </div>
              )}

              <RelationSection
                label="Callers"
                items={symbolDetail.callers.map((c) => c.source)}
                onSelect={(id) => setSelectedSymbolId(id)}
              />
              <RelationSection
                label="Callees"
                items={symbolDetail.callees.map((c) => c.target)}
                onSelect={(id) => setSelectedSymbolId(id)}
              />
              <RelationSection
                label="Related Tests"
                items={symbolDetail.related_tests.map((c) => c.source)}
                onSelect={(id) => setSelectedSymbolId(id)}
              />
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

function RelationSection({
  label,
  items,
  onSelect,
}: {
  label: string;
  items: { id: string; qualified_name: string }[];
  onSelect: (id: string) => void;
}) {
  if (items.length === 0) return null;
  return (
    <div className="space-y-1.5">
      <div className="text-[11px] uppercase tracking-wider text-zinc-500 font-semibold">
        {label} ({items.length})
      </div>
      <div className="space-y-1">
        {items.slice(0, 8).map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => onSelect(item.id)}
            className="w-full text-left rounded border border-zinc-800 bg-zinc-950 hover:border-indigo-500/40 px-2.5 py-1 text-xs font-mono text-zinc-200 truncate cursor-pointer"
          >
            {item.qualified_name}
          </button>
        ))}
      </div>
    </div>
  );
}
