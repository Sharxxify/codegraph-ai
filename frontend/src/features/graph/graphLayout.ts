import { MarkerType, type Edge } from "@xyflow/react";
import type { GraphEdgeData, GraphNodeData } from "../../types/api";
import type { CodeGraphFlowNode } from "./GraphNodeCard";

const EDGE_COLORS: Record<string, string> = {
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
 * Compute deterministic, non-overlapping positions grouped by architectural tier
 * (or BFS hop depth when centered on a symbol).
 */
export function buildFlowElements(
  nodes: GraphNodeData[],
  edges: GraphEdgeData[],
  centerSymbolId: string | null
): { flowNodes: CodeGraphFlowNode[]; flowEdges: Edge[] } {
  const colMap = new Map<number, GraphNodeData[]>();

  if (centerSymbolId && nodes.some((n) => n.id === centerSymbolId)) {
    // Undirected BFS distance from centerSymbolId for neat radial-to-column spread
    const adj = new Map<string, string[]>();
    for (const e of edges) {
      adj.set(e.source, [...(adj.get(e.source) ?? []), e.target]);
      adj.set(e.target, [...(adj.get(e.target) ?? []), e.source]);
    }
    const dist = new Map<string, number>([[centerSymbolId, 0]]);
    const queue = [centerSymbolId];
    while (queue.length > 0) {
      const curr = queue.shift()!;
      const d = dist.get(curr)!;
      for (const nxt of adj.get(curr) ?? []) {
        if (!dist.has(nxt)) {
          dist.set(nxt, d + 1);
          queue.push(nxt);
        }
      }
    }
    for (const n of nodes) {
      const col = dist.get(n.id) ?? 3;
      colMap.set(col, [...(colMap.get(col) ?? []), n]);
    }
  } else {
    // Group by symbol_type tier, sorted by file_path and start_line
    const sorted = [...nodes].sort((a, b) => {
      const fcmp = a.file_path.localeCompare(b.file_path);
      return fcmp !== 0 ? fcmp : a.start_line - b.start_line;
    });
    for (const n of sorted) {
      const col = TYPE_COLUMN_ORDER[n.symbol_type.toLowerCase()] ?? 2;
      colMap.set(col, [...(colMap.get(col) ?? []), n]);
    }
  }

  const colSpacing = 310;
  const rowSpacing = 115;
  const sortedCols = Array.from(colMap.keys()).sort((a, b) => a - b);

  const flowNodes: CodeGraphFlowNode[] = [];
  sortedCols.forEach((colKey, colIndex) => {
    const items = colMap.get(colKey) ?? [];
    items.forEach((sym, rowIndex) => {
      flowNodes.push({
        id: sym.id,
        type: "codeSymbol",
        position: {
          x: colIndex * colSpacing,
          y: rowIndex * rowSpacing,
        },
        data: {
          symbol: sym,
          isFocused: sym.id === centerSymbolId,
        },
      });
    });
  });

  const flowEdges: Edge[] = edges.map((e, idx) => {
    const color = EDGE_COLORS[e.relationship_type] ?? "#71717a";
    return {
      id: `${e.source}-${e.target}-${e.relationship_type}-${idx}`,
      source: e.source,
      target: e.target,
      label: e.relationship_type,
      animated: e.relationship_type === "CALLS",
      style: {
        stroke: color,
        strokeWidth: e.relationship_type === "CONTAINS" ? 1 : 1.75,
        opacity: e.relationship_type === "CONTAINS" ? 0.45 : 0.9,
      },
      labelStyle: {
        fill: "#a1a1aa",
        fontSize: 10,
        fontFamily: "monospace",
      },
      labelBgStyle: {
        fill: "#09090b",
        fillOpacity: 0.85,
      },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color,
        width: 14,
        height: 14,
      },
    };
  });

  return { flowNodes, flowEdges };
}
