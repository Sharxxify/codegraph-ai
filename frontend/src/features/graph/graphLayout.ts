import { MarkerType, type Edge } from "@xyflow/react";
import type { GraphEdgeData, GraphNodeData } from "../../types/api";
import type { CodeGraphFlowNode } from "./GraphNodeCard";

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

/**
 * Compute clean, spacious React Flow nodes and edges.
 * - When focusedSymbolId is set, lays out incoming callers/importers on the LEFT,
 *   the focused node in the CENTER, and outgoing callees/imports on the RIGHT.
 * - When in overview mode with a single tier (e.g. Modules only), arranges nodes
 *   into a balanced topological/grid layout instead of one giant vertical stack.
 * - Highlights only the active node's neighborhood and dims unrelated nodes/edges.
 */
export function buildFlowElements(
  nodes: GraphNodeData[],
  edges: GraphEdgeData[],
  focusedSymbolId: string | null,
  activeSymbolId: string | null
): { flowNodes: CodeGraphFlowNode[]; flowEdges: Edge[] } {
  const positionMap = new Map<string, { x: number; y: number }>();

  const colSpacing = 290;
  const rowSpacing = 96;

  if (focusedSymbolId && nodes.some((n) => n.id === focusedSymbolId)) {
    // Directed left-to-right flow centered on focusedSymbolId:
    // negative cols = incoming predecessors, 0 = focus, positive cols = outgoing successors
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
      // Single-tier overview (e.g., Module Map): arrange in a balanced 2D grid
      const cols = Math.max(2, Math.min(5, Math.ceil(Math.sqrt(sorted.length))));
      sorted.forEach((sym, i) => {
        const col = i % cols;
        const row = Math.floor(i / cols);
        positionMap.set(sym.id, {
          x: col * colSpacing,
          y: row * rowSpacing,
        });
      });
    } else {
      // Multi-tier overview: group by symbol_type tier, wrapping tall tiers into sub-columns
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

  // Compute direct neighborhood of activeSymbolId for clean highlighting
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
      // Only show edge labels and subtle animation on edges connected to the selected node!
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
