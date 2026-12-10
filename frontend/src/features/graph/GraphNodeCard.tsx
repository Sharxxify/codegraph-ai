import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { Box, Braces, FileCode2, FlaskConical, FunctionSquare } from "lucide-react";
import type { GraphNodeData } from "../../types/api";

export interface CustomGraphNodePayload extends Record<string, unknown> {
  symbol: GraphNodeData;
  isFocused: boolean;
}

export type CodeGraphFlowNode = Node<CustomGraphNodePayload, "codeSymbol">;

const TYPE_STYLES: Record<
  string,
  { border: string; badge: string; headerBg: string; icon: typeof Box }
> = {
  module: {
    border: "border-sky-500/50",
    badge: "bg-sky-500/15 text-sky-300",
    headerBg: "bg-sky-500/10",
    icon: FileCode2,
  },
  class: {
    border: "border-amber-500/50",
    badge: "bg-amber-500/15 text-amber-300",
    headerBg: "bg-amber-500/10",
    icon: Box,
  },
  function: {
    border: "border-indigo-500/50",
    badge: "bg-indigo-500/15 text-indigo-300",
    headerBg: "bg-indigo-500/10",
    icon: FunctionSquare,
  },
  method: {
    border: "border-violet-500/50",
    badge: "bg-violet-500/15 text-violet-300",
    headerBg: "bg-violet-500/10",
    icon: Braces,
  },
};

export function GraphNodeCard({
  data,
  selected,
}: NodeProps<CodeGraphFlowNode>) {
  const { symbol, isFocused } = data;
  const style = TYPE_STYLES[symbol.symbol_type.toLowerCase()] ?? TYPE_STYLES.function;
  const Icon = symbol.is_test ? FlaskConical : style.icon;

  return (
    <div
      className={`min-w-[205px] max-w-[250px] rounded-lg border bg-zinc-900 shadow-lg transition-all ${
        selected || isFocused
          ? "border-indigo-400 ring-2 ring-indigo-500/40"
          : `${style.border} hover:border-zinc-400`
      }`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!w-2 !h-2 !bg-zinc-400 !border-zinc-900"
      />

      <div
        className={`px-2.5 py-1.5 border-b border-zinc-800/80 flex items-center justify-between gap-2 rounded-t-lg ${style.headerBg}`}
      >
        <span
          className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-mono uppercase ${style.badge}`}
        >
          <Icon className="w-3 h-3" />
          {symbol.symbol_type}
        </span>
        {symbol.is_test && (
          <span className="rounded bg-emerald-500/20 text-emerald-300 px-1.5 py-0.5 text-[10px] font-mono uppercase">
            test
          </span>
        )}
      </div>

      <div className="px-3 py-2 space-y-1">
        <div
          className="text-xs font-semibold font-mono text-zinc-100 truncate"
          title={symbol.qualified_name}
        >
          {symbol.qualified_name}
        </div>
        <div
          className="text-[10px] font-mono text-zinc-500 truncate"
          title={`${symbol.file_path}:L${symbol.start_line}-L${symbol.end_line}`}
        >
          {symbol.file_path}:L{symbol.start_line}
        </div>
      </div>

      <Handle
        type="source"
        position={Position.Right}
        className="!w-2 !h-2 !bg-indigo-400 !border-zinc-900"
      />
    </div>
  );
}
