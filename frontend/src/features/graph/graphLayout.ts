import { MarkerType, type Edge } from "@xyflow/react";
import type { GraphEdgeData, GraphNodeData } from "../../types/api";
import type { CodeGraphFlowNode } from "./GraphNodeCard";
import type { RadialSpokeEdgeData } from "./RadialSpokeEdge";

export const EDGE_COLORS: Record<string, string> = {
  CALLS: "#818cf8",     // indigo-400
  IMPORTS: "#38bdf8",   // sky-400
  INHERITS: "#fbbf24",  // amber-400
  CONTAINS: "#52525b",  // zinc-600
  EXPORTS: "#a78bfa",   // violet-400
  TESTS: "#34d399",     // emerald-400
};

const TYPE_COLUMN_ORDER: Record<string, number> = {
  module: 0,
  class: 1,
  function: 2,
  method: 3,
};

/** Pick the highest-degree node in the graph as default radial hub. */
export function pickDefaultHubId(
  nodes: GraphNodeData[],
  edges: GraphEdgeData[]
): string | null {
  if (nodes.length === 0) return null;
  const degree = new Map<string, number>();
  for (const e of edges) {
    degree.set(e.source, (degree.get(e.source) ?? 0) + 1);
    degree.set(e.target, (degree.get(e.target) ?? 0) + 1);
  }
  const sorted = [...nodes].sort(
    (a, b) => (degree.get(b.id) ?? 0) - (degree.get(a.id) ?? 0)
  );
  return sorted[0]?.id ?? null;
}

/**
 * Hub-and-spoke radial layout matching circular infographic diagrams:
 * - Center hub circle (128x128) at (0, 0)
 * - Incoming callers/importers arranged in a left arc
 * - Outgoing callees/imports/tests arranged in a right arc
 * - Straight radial spoke edges trimmed to exact circle radii with connector dots
 */
export function buildRadialElements(
  nodes: GraphNodeData[],
  edges: GraphEdgeData[],
  hubId: string | null,
  activeSymbolId: string | null
): {
  flowNodes: CodeGraphFlowNode[];
  flowEdges: Edge[];
  hiddenCount: number;
  resolvedHubId: string | null;
} {
  if (nodes.length === 0) {
    return { flowNodes: [], flowEdges: [], hiddenCount: 0, resolvedHubId: null };
  }

  const nodeMap = new Map(nodes.map((n) => [n.id, n]));
  const resolvedHubId =
    hubId && nodeMap.has(hubId) ? hubId : pickDefaultHubId(nodes, edges);

  if (!resolvedHubId) {
    return { flowNodes: [], flowEdges: [], hiddenCount: 0, resolvedHubId: null };
  }

  const hubNode = nodeMap.get(resolvedHubId)!;

  // Partition direct neighbors into left (incoming) and right (outgoing)
  const leftEntries: { node: GraphNodeData; relType: string }[] = [];
  const rightEntries: { node: GraphNodeData; relType: string }[] = [];
  const placedIds = new Set<string>([resolvedHubId]);

  for (const e of edges) {
    if (e.target === resolvedHubId && nodeMap.has(e.source) && !placedIds.has(e.source)) {
      placedIds.add(e.source);
      leftEntries.push({ node: nodeMap.get(e.source)!, relType: e.relationship_type });
    }
  }
  for (const e of edges) {
    if (e.source === resolvedHubId && nodeMap.has(e.target) && !placedIds.has(e.target)) {
      placedIds.add(e.target);
      rightEntries.push({ node: nodeMap.get(e.target)!, relType: e.relationship_type });
    }
  }

  const MAX_PER_ARC = 7;
  const hiddenCount =
    Math.max(0, leftEntries.length - MAX_PER_ARC) +
    Math.max(0, rightEntries.length - MAX_PER_ARC);

  const visibleLeft = leftEntries.slice(0, MAX_PER_ARC);
  const visibleRight = rightEntries.slice(0, MAX_PER_ARC);

  const maxSide = Math.max(visibleLeft.length, visibleRight.length, 1);
  const radius = Math.max(245, Math.min(390, 175 + maxSide * 42));

  // Place center hub so its center is exactly (0, 0) -> top-left is (-64, -64)
  const HUB_HALF = 64;
  const OUTER_HALF = 40;

  const flowNodes: CodeGraphFlowNode[] = [
    {
      id: hubNode.id,
      type: "codeSymbol",
      position: { x: -HUB_HALF, y: -HUB_HALF },
      data: {
        symbol: hubNode,
        variant: "radial-center",
        isFocused: true,
        isHighlighted: activeSymbolId === hubNode.id,
        isDimmed: false,
      },
    },
  ];

  function placeArc(
    items: { node: GraphNodeData; relType: string }[],
    side: "left" | "right"
  ) {
    const n = items.length;
    if (n === 0) return;
    const maxSpanDeg = Math.min(62, 18 + (n - 1) * 14);
    const maxSpanRad = (maxSpanDeg * Math.PI) / 180;

    items.forEach((entry, idx) => {
      const alpha =
        n === 1 ? 0 : -maxSpanRad + (2 * maxSpanRad * idx) / (n - 1);
      const cx = (side === "left" ? -1 : 1) * radius * Math.cos(alpha);
      const cy = radius * Math.sin(alpha);

      const isSelected = activeSymbolId === entry.node.id;
      const hasOtherSelection = Boolean(
        activeSymbolId && activeSymbolId !== resolvedHubId && !isSelected
      );

      flowNodes.push({
        id: entry.node.id,
        type: "codeSymbol",
        position: { x: cx - OUTER_HALF, y: cy - OUTER_HALF },
        data: {
          symbol: entry.node,
          variant: "radial-outer",
          side,
          relationTag: entry.relType,
          isFocused: false,
          isHighlighted: isSelected,
          isDimmed: hasOtherSelection,
        },
      });
    });
  }

  placeArc(visibleLeft, "left");
  placeArc(visibleRight, "right");

  const visibleIdSet = new Set(flowNodes.map((n) => n.id));
  const hasOuterSelection = Boolean(
    activeSymbolId &&
      activeSymbolId !== resolvedHubId &&
      visibleIdSet.has(activeSymbolId)
  );

  // Build straight spoke edges connecting center hub to visible outer nodes
  const flowEdges: Edge[] = edges
    .filter(
      (e) =>
        (e.source === resolvedHubId || e.target === resolvedHubId) &&
        visibleIdSet.has(e.source) &&
        visibleIdSet.has(e.target)
    )
    .map((e, idx) => {
      const color = EDGE_COLORS[e.relationship_type] ?? "#818cf8";
      const touchesActive =
        Boolean(activeSymbolId) &&
        (e.source === activeSymbolId || e.target === activeSymbolId);

      const edgeData: RadialSpokeEdgeData = {
        relationshipType: e.relationship_type,
        color,
        sourceRadius: e.source === resolvedHubId ? HUB_HALF : OUTER_HALF,
        targetRadius: e.target === resolvedHubId ? HUB_HALF : OUTER_HALF,
        showLabel: touchesActive && activeSymbolId !== resolvedHubId,
        dimmed: hasOuterSelection && !touchesActive,
      };

      return {
        id: `spoke-${e.source}-${e.target}-${e.relationship_type}-${idx}`,
        source: e.source,
        target: e.target,
        type: "radialSpoke",
        data: edgeData,
      };
    });

  return { flowNodes, flowEdges, hiddenCount, resolvedHubId };
}

/**
 * Clean layered layout for inspecting full multi-hop symbol graphs.
 */
export function buildLayeredElements(
  nodes: GraphNodeData[],
  edges: GraphEdgeData[],
  focusedSymbolId: string | null,
  activeSymbolId: string | null
): { flowNodes: CodeGraphFlowNode[]; flowEdges: Edge[] } {
  const positionMap = new Map<string, { x: number; y: number }>();

  const colSpacing = 290;
  const rowSpacing = 96;

  if (focusedSymbolId && nodes.some((n) => n.id === focusedSymbolId)) {
    const incoming = new Map<string, string[]>();
    const outgoing = new Map<string, string[]>();
    for (const e of edges) {
      outgoing.set(e.source, [...(outgoing.get(e.source) ?? []), e.target]);
      incoming.set(e.target, [...(incoming.get(e.target) ?? []), e.source]);
    }

    const colAssign = new Map<string, number>([[focusedSymbolId, 0]]);
    const outQueue = [focusedSymbolId];
    while (outQueue.length > 0) {
      const curr = outQueue.shift()!;
      const col = colAssign.get(curr)!;
      if (col >= 3) continue;
      for (const nxt of outgoing.get(curr) ?? []) {
        if (!colAssign.has(nxt)) {
          colAssign.set(nxt, col + 1);
          outQueue.push(nxt);
        }
      }
    }

    const inQueue = [focusedSymbolId];
    while (inQueue.length > 0) {
      const curr = inQueue.shift()!;
      const col = colAssign.get(curr)!;
      if (col <= -3) continue;
      for (const prev of incoming.get(curr) ?? []) {
        if (!colAssign.has(prev)) {
          colAssign.set(prev, col - 1);
          inQueue.push(prev);
        }
      }
    }

    const colBuckets = new Map<number, GraphNodeData[]>();
    for (const n of nodes) {
      const col = colAssign.get(n.id) ?? 2;
      colBuckets.set(col, [...(colBuckets.get(col) ?? []), n]);
    }

    const sortedCols = Array.from(colBuckets.keys()).sort((a, b) => a - b);
    const maxRows = Math.max(...Array.from(colBuckets.values()).map((b) => b.length), 1);

    sortedCols.forEach((colKey, idx) => {
      const items = colBuckets.get(colKey) ?? [];
      const yOffset = ((maxRows - items.length) * rowSpacing) / 2;
      items.forEach((sym, rowIdx) => {
        positionMap.set(sym.id, {
          x: idx * colSpacing,
          y: yOffset + rowIdx * rowSpacing,
        });
      });
    });
  } else {
    const distinctTypes = new Set(nodes.map((n) => n.symbol_type.toLowerCase()));
    const sorted = [...nodes].sort((a, b) => {
      const fcmp = a.file_path.localeCompare(b.file_path);
      return fcmp !== 0 ? fcmp : a.start_line - b.start_line;
    });

    if (distinctTypes.size <= 1) {
      const cols = Math.max(2, Math.min(5, Math.ceil(Math.sqrt(sorted.length))));
      sorted.forEach((sym, i) => {
        positionMap.set(sym.id, {
          x: (i % cols) * colSpacing,
          y: Math.floor(i / cols) * rowSpacing,
        });
      });
    } else {
      const maxPerSubCol = 9;
      const tiers = new Map<number, GraphNodeData[]>();
      for (const n of sorted) {
        const tier = TYPE_COLUMN_ORDER[n.symbol_type.toLowerCase()] ?? 2;
        tiers.set(tier, [...(tiers.get(tier) ?? []), n]);
      }

      let currentCol = 0;
      const orderedTiers = Array.from(tiers.keys()).sort((a, b) => a - b);
      for (const tierKey of orderedTiers) {
        const items = tiers.get(tierKey) ?? [];
        const subCols = Math.ceil(items.length / maxPerSubCol);
        items.forEach((sym, idx) => {
          const subCol = Math.floor(idx / maxPerSubCol);
          const row = idx % maxPerSubCol;
          positionMap.set(sym.id, {
            x: (currentCol + subCol) * colSpacing,
            y: row * rowSpacing,
          });
        });
        currentCol += Math.max(1, subCols);
      }
    }
  }

  const highlightedIds = new Set<string>();
  if (activeSymbolId) {
    highlightedIds.add(activeSymbolId);
    for (const e of edges) {
      if (e.source === activeSymbolId) highlightedIds.add(e.target);
      if (e.target === activeSymbolId) highlightedIds.add(e.source);
    }
  }

  const hasSelection = Boolean(activeSymbolId && nodes.some((n) => n.id === activeSymbolId));

  const flowNodes: CodeGraphFlowNode[] = nodes.map((sym) => ({
    id: sym.id,
    type: "codeSymbol",
    position: positionMap.get(sym.id) ?? { x: 0, y: 0 },
    data: {
      symbol: sym,
      variant: "layered",
      isFocused: sym.id === focusedSymbolId,
      isHighlighted: hasSelection && highlightedIds.has(sym.id),
      isDimmed: hasSelection && !highlightedIds.has(sym.id),
    },
  }));

  const flowEdges: Edge[] = edges.map((e, idx) => {
    const color = EDGE_COLORS[e.relationship_type] ?? "#71717a";
    const isConnectedToActive =
      hasSelection && (e.source === activeSymbolId || e.target === activeSymbolId);

    const opacity = hasSelection
      ? isConnectedToActive
        ? 0.95
        : 0.12
      : e.relationship_type === "CONTAINS"
        ? 0.3
        : 0.65;

    return {
      id: `${e.source}-${e.target}-${e.relationship_type}-${idx}`,
      source: e.source,
      target: e.target,
      type: "smoothstep",
      label: isConnectedToActive ? e.relationship_type : undefined,
      animated: isConnectedToActive && e.relationship_type === "CALLS",
      style: {
        stroke: color,
        strokeWidth: isConnectedToActive ? 2.2 : 1.4,
        opacity,
      },
      labelStyle: {
        fill: "#e4e4e7",
        fontSize: 10,
        fontFamily: "monospace",
      },
      labelBgStyle: {
        fill: "#18181b",
        fillOpacity: 0.9,
      },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color,
        width: 13,
        height: 13,
      },
    };
  });

  return { flowNodes, flowEdges };
}
