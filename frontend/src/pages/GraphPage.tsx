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
  LayoutGrid,
  Network,
  Orbit,
  RotateCcw,
  Search,
  SlidersHorizontal,
  X,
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
import { RadialSpokeEdge } from "../features/graph/RadialSpokeEdge";
import {
  buildLayeredElements,
  buildRadialElements,
  EDGE_COLORS,
} from "../features/graph/graphLayout";

interface GraphPageProps {
  repo: Repository | null;
  focusedSymbolId: string | null;
  onFocusSymbolChange: (symbolId: string | null) => void;
  onInspectSource: (target: SourceInspectionTarget) => void;
  onAnalyzeImpact: (symbolId: string) => void;
}

type LayoutMode = "radial" | "layered";
type ViewPreset = "modules" | "calls" | "all";

const ALL_NODE_TYPES = ["module", "class", "function", "method"];
const ALL_EDGE_TYPES = [
  "CALLS",
  "IMPORTS",
  "INHERITS",
  "CONTAINS",
  "EXPORTS",
  "TESTS",
];

const PRESETS: Record<
  ViewPreset,
  { label: string; nodeTypes: string[]; edgeTypes: string[]; maxNodes: number }
> = {
  modules: {
    label: "Modules & Imports",
    nodeTypes: ["module"],
    edgeTypes: ["IMPORTS"],
    maxNodes: 45,
  },
  calls: {
    label: "Call Graph",
    nodeTypes: ["class", "function", "method"],
    edgeTypes: ["CALLS", "INHERITS", "TESTS"],
    maxNodes: 50,
  },
  all: {
    label: "All Symbols",
    nodeTypes: ["module", "class", "function", "method"],
    edgeTypes: ["CALLS", "IMPORTS", "INHERITS", "TESTS"],
    maxNodes: 75,
  },
};

const nodeTypes = { codeSymbol: GraphNodeCard };
const edgeTypes = { radialSpoke: RadialSpokeEdge };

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

  const [layoutMode, setLayoutMode] = useState<LayoutMode>("radial");
  const [preset, setPreset] = useState<ViewPreset>("all");
  const [showFilters, setShowFilters] = useState(false);
  const [searchTerm, setSearchTerm] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [depth, setDepth] = useState(1);
  const [maxNodes, setMaxNodes] = useState(PRESETS.all.maxNodes);
  const [selectedNodeTypes, setSelectedNodeTypes] = useState<string[]>(
    ALL_NODE_TYPES
  );
  const [selectedEdgeTypes, setSelectedEdgeTypes] = useState<string[]>(
    PRESETS.all.edgeTypes
  );

  const [selectedSymbolId, setSelectedSymbolId] = useState<string | null>(
    focusedSymbolId
  );
  const [resolvedHubId, setResolvedHubId] = useState<string | null>(
    focusedSymbolId
  );
  const [hiddenRadialCount, setHiddenRadialCount] = useState(0);
  const [symbolDetail, setSymbolDetail] = useState<SymbolDetailResponse | null>(
    null
  );
  const [loadingDetail, setLoadingDetail] = useState(false);

  useEffect(() => {
    if (focusedSymbolId) {
      setPreset("all");
      setSelectedNodeTypes(ALL_NODE_TYPES);
      setSelectedEdgeTypes(PRESETS.all.edgeTypes);
      setSelectedSymbolId(focusedSymbolId);
    }
  }, [focusedSymbolId]);

  const fetchGraph = useCallback(async () => {
    if (!repo || repo.status !== "completed") return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.getGraph(repo.id, {
        center_symbol_id: focusedSymbolId ?? undefined,
        depth: layoutMode === "radial" ? 1 : depth,
        symbol_types: selectedNodeTypes,
        relationship_types: selectedEdgeTypes,
        search: appliedSearch || undefined,
        max_nodes: maxNodes,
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
    layoutMode,
    depth,
    selectedNodeTypes,
    selectedEdgeTypes,
    appliedSearch,
    maxNodes,
  ]);

  useEffect(() => {
    void fetchGraph();
  }, [fetchGraph]);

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

  const activeHighlightId = selectedSymbolId ?? focusedSymbolId;

  useEffect(() => {
    if (!graphData) {
      setNodes([]);
      setEdges([]);
      setResolvedHubId(null);
      setHiddenRadialCount(0);
      return;
    }

    if (layoutMode === "radial") {
      const { flowNodes, flowEdges, hiddenCount, resolvedHubId: rHub } =
        buildRadialElements(
          graphData.nodes,
          graphData.edges,
          focusedSymbolId,
          activeHighlightId
        );
      setNodes(flowNodes);
      setEdges(flowEdges);
      setResolvedHubId(rHub);
      setHiddenRadialCount(hiddenCount);
    } else {
      const { flowNodes, flowEdges } = buildLayeredElements(
        graphData.nodes,
        graphData.edges,
        focusedSymbolId,
        activeHighlightId
      );
      setNodes(flowNodes);
      setEdges(flowEdges);
      setResolvedHubId(focusedSymbolId);
      setHiddenRadialCount(0);
    }
  }, [
    graphData,
    layoutMode,
    focusedSymbolId,
    activeHighlightId,
    setNodes,
    setEdges,
  ]);

  const onNodeClick: NodeMouseHandler<CodeGraphFlowNode> = (_e, node) => {
    setSelectedSymbolId(node.id);
  };

  const onNodeDoubleClick: NodeMouseHandler<CodeGraphFlowNode> = (_e, node) => {
    onFocusSymbolChange(node.id);
  };

  function applyPreset(next: ViewPreset) {
    setPreset(next);
    onFocusSymbolChange(null);
    setSelectedSymbolId(null);
    setSelectedNodeTypes(PRESETS[next].nodeTypes);
    setSelectedEdgeTypes(PRESETS[next].edgeTypes);
    setMaxNodes(PRESETS[next].maxNodes);
  }

  function toggleItem(
    list: string[],
    value: string,
    setter: (v: string[]) => void
  ) {
    if (list.includes(value)) {
      if (list.length > 1) setter(list.filter((x) => x !== value));
    } else {
      setter([...list, value]);
    }
  }

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = searchTerm.trim();
    onFocusSymbolChange(null);
    setSelectedSymbolId(null);
    if (cleaned) {
      setPreset("all");
      setSelectedNodeTypes(ALL_NODE_TYPES);
      setSelectedEdgeTypes(PRESETS.all.edgeTypes);
    }
    setAppliedSearch(cleaned);
  }

  function handleReset() {
    setSearchTerm("");
    setAppliedSearch("");
    setSelectedSymbolId(null);
    applyPreset("all");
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

  const hubOptions = graphData?.nodes ?? [];

  return (
    <div className="h-[calc(100vh-118px)] flex flex-col gap-3">
      {/* Compact Primary Toolbar */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 px-3.5 py-2.5 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Layout Mode + View Presets */}
          <div className="flex items-center gap-2.5 flex-wrap">
            {/* Radial vs Layered switcher */}
            <div className="inline-flex rounded-lg border border-zinc-800 bg-zinc-950 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setLayoutMode("radial")}
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                  layoutMode === "radial"
                    ? "bg-indigo-600 text-white"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                <Orbit className="w-3.5 h-3.5" />
                Radial Hub
              </button>
              <button
                type="button"
                onClick={() => setLayoutMode("layered")}
                className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                  layoutMode === "layered"
                    ? "bg-indigo-600 text-white"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                <LayoutGrid className="w-3.5 h-3.5" />
                Layered
              </button>
            </div>

            {/* Hub selector in Radial mode */}
            {layoutMode === "radial" && hubOptions.length > 0 && (
              <label className="inline-flex items-center gap-1.5 text-xs text-zinc-400">
                <span>Center:</span>
                <select
                  value={resolvedHubId ?? ""}
                  onChange={(e) => {
                    onFocusSymbolChange(e.target.value || null);
                  }}
                  className="rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1 text-xs font-mono text-zinc-100 max-w-[200px]"
                >
                  {hubOptions.map((n) => (
                    <option key={n.id} value={n.id}>
                      {n.qualified_name} ({n.symbol_type})
                    </option>
                  ))}
                </select>
              </label>
            )}

            {/* Presets */}
            <div className="inline-flex rounded-lg border border-zinc-800 bg-zinc-950 p-0.5 text-xs">
              {(Object.keys(PRESETS) as ViewPreset[]).map((key) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => applyPreset(key)}
                  className={`rounded-md px-2.5 py-1 font-medium transition-colors cursor-pointer ${
                    preset === key && !focusedSymbolId
                      ? "bg-zinc-800 text-zinc-100"
                      : "text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  {PRESETS[key].label}
                </button>
              ))}
            </div>

            {layoutMode === "layered" && focusedSymbolId && (
              <div className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/10 px-2.5 py-1 text-xs text-indigo-200">
                <Crosshair className="w-3.5 h-3.5 text-indigo-400" />
                <select
                  value={depth}
                  onChange={(e) => setDepth(Number(e.target.value))}
                  className="bg-transparent text-[11px] text-zinc-100 focus:outline-none"
                >
                  <option value={1} className="bg-zinc-900">1 hop</option>
                  <option value={2} className="bg-zinc-900">2 hops</option>
                  <option value={3} className="bg-zinc-900">3 hops</option>
                </select>
              </div>
            )}
          </div>

          {/* Search + Filters + Reset */}
          <div className="flex items-center gap-2 flex-wrap">
            <form onSubmit={handleSearchSubmit} className="flex items-center gap-1.5">
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-zinc-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder="Find symbol..."
                  className="rounded-lg border border-zinc-800 bg-zinc-950 pl-8 pr-3 py-1.5 text-xs text-zinc-100 placeholder:text-zinc-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/40 w-40"
                />
              </div>
              <button
                type="submit"
                className="rounded-lg bg-zinc-800 hover:bg-zinc-700 px-2.5 py-1.5 text-xs font-medium text-zinc-100 cursor-pointer"
              >
                Find
              </button>
            </form>

            <button
              type="button"
              onClick={() => setShowFilters((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                showFilters
                  ? "border-indigo-500/50 bg-indigo-500/15 text-indigo-200"
                  : "border-zinc-800 bg-zinc-950 text-zinc-300 hover:bg-zinc-800"
              }`}
            >
              <SlidersHorizontal className="w-3.5 h-3.5" />
              Filters
            </button>

            {(appliedSearch || focusedSymbolId || selectedSymbolId) && (
              <button
                type="button"
                onClick={handleReset}
                className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 px-2.5 py-1.5 text-xs text-zinc-300 hover:bg-zinc-800 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                Reset
              </button>
            )}
          </div>
        </div>

        {/* Collapsible Fine-Grained Filters */}
        {showFilters && (
          <div className="pt-2.5 border-t border-zinc-800/80 flex flex-wrap items-center gap-4 text-[11px]">
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-zinc-500 uppercase tracking-wider font-semibold">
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
              <span className="text-zinc-500 uppercase tracking-wider font-semibold">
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

            <label className="inline-flex items-center gap-1.5 text-zinc-400">
              <span>Max nodes:</span>
              <select
                value={maxNodes}
                onChange={(e) => setMaxNodes(Number(e.target.value))}
                className="rounded border border-zinc-800 bg-zinc-950 px-2 py-0.5 text-zinc-200"
              >
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={75}>75</option>
                <option value={150}>150</option>
              </select>
            </label>
          </div>
        )}
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void fetchGraph()} />}

      {/* Canvas Container */}
      <div className="flex-1 min-h-0 flex gap-3 relative">
        <div className="flex-1 rounded-xl border border-zinc-800 bg-zinc-950 relative overflow-hidden min-h-[440px]">
          {loading ? (
            <div className="p-6">
              <LoadingSkeleton rows={6} />
            </div>
          ) : nodes.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center p-6 gap-3 text-sm text-zinc-500">
              <p>No symbols match the current view or filters.</p>
              {preset !== "all" && (
                <button
                  type="button"
                  onClick={() => applyPreset("all")}
                  className="rounded-lg bg-zinc-800 hover:bg-zinc-700 px-3 py-1.5 text-xs text-zinc-200 cursor-pointer"
                >
                  Switch to All Symbols
                </button>
              )}
            </div>
          ) : (
            <ReactFlow
              key={`${layoutMode}-${resolvedHubId ?? "none"}-${preset}`}
              nodes={nodes}
              edges={edges}
              nodeTypes={nodeTypes}
              edgeTypes={edgeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onNodeClick={onNodeClick}
              onNodeDoubleClick={onNodeDoubleClick}
              onPaneClick={() => setSelectedSymbolId(null)}
              fitView
              fitViewOptions={{ padding: layoutMode === "radial" ? 0.35 : 0.25 }}
              minZoom={0.15}
              maxZoom={2}
            >
              <Background color="#27272a" gap={24} size={1} />
              <Controls showInteractive={false} />
              <MiniMap
                nodeColor="#6366f1"
                maskColor="rgba(9, 9, 11, 0.78)"
                pannable
                zoomable
              />
            </ReactFlow>
          )}

          {/* Arc side headers in Radial mode */}
          {layoutMode === "radial" && nodes.length > 1 && (
            <>
              <div className="pointer-events-none absolute top-3 left-4 z-10 text-[10px] font-mono uppercase tracking-wider text-zinc-500">
                ← Incoming (Callers / Importers)
              </div>
              <div className="pointer-events-none absolute top-3 right-4 z-10 text-[10px] font-mono uppercase tracking-wider text-zinc-500">
                Outgoing (Callees / Imports) →
              </div>
            </>
          )}

          {/* Compact Legend & Tip Overlay */}
          <div className="pointer-events-none absolute bottom-3 left-14 z-10 hidden sm:flex items-center gap-3 rounded-lg border border-zinc-800/90 bg-zinc-950/90 px-3 py-1.5 text-[11px] text-zinc-400 backdrop-blur-sm">
            {selectedEdgeTypes.map((et) => (
              <span key={et} className="inline-flex items-center gap-1.5 font-mono">
                <span
                  className="w-2.5 h-0.5 rounded-full"
                  style={{ backgroundColor: EDGE_COLORS[et] ?? "#71717a" }}
                />
                {et}
              </span>
            ))}
            {hiddenRadialCount > 0 && (
              <span className="text-amber-300 pl-1 border-l border-zinc-800">
                +{hiddenRadialCount} more neighbors (open Layered view)
              </span>
            )}
            <span className="text-zinc-600 pl-1 border-l border-zinc-800">
              Click: details · Double-click: center hub
            </span>
          </div>
        </div>

        {/* Slide-in Details Panel (only rendered when a node is selected) */}
        {selectedSymbolId && (
          <aside className="w-80 xl:w-96 shrink-0 rounded-xl border border-zinc-800 bg-zinc-900/90 p-4 overflow-y-auto flex flex-col gap-4">
            <div className="flex items-start justify-between gap-2 border-b border-zinc-800 pb-3">
              {loadingDetail ? (
                <div className="flex-1">
                  <LoadingSkeleton rows={1} />
                </div>
              ) : symbolDetail ? (
                <div className="space-y-1.5 min-w-0">
                  <SymbolTypeBadge
                    symbolType={symbolDetail.symbol_type}
                    isTest={symbolDetail.is_test}
                  />
                  <h3 className="text-sm font-bold font-mono text-zinc-100 break-words pt-0.5">
                    {symbolDetail.qualified_name}
                  </h3>
                  <p className="text-xs font-mono text-zinc-400 break-all">
                    {symbolDetail.file_path}:L{symbolDetail.start_line}–L
                    {symbolDetail.end_line}
                  </p>
                </div>
              ) : (
                <div className="text-xs text-zinc-500">Details unavailable</div>
              )}

              <button
                type="button"
                onClick={() => setSelectedSymbolId(null)}
                aria-label="Close symbol details"
                className="p-1 rounded-md text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {!loadingDetail && symbolDetail && (
              <>
                <div className="grid grid-cols-1 gap-2">
                  <button
                    type="button"
                    onClick={() => onFocusSymbolChange(symbolDetail.id)}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white transition-colors cursor-pointer"
                  >
                    <Crosshair className="w-3.5 h-3.5" />
                    Center Hub Here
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
                      Full Source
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
                  label="Imports"
                  items={symbolDetail.imports.map((c) => c.target)}
                  onSelect={(id) => setSelectedSymbolId(id)}
                />
                <RelationSection
                  label="Importers"
                  items={symbolDetail.importers.map((c) => c.source)}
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
        )}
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
