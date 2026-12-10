import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { Box, Braces, FileCode2, FlaskConical, FunctionSquare } from "lucide-react";
import type { GraphNodeData } from "../../types/api";

export interface CustomGraphNodePayload extends Record<string, unknown> {
  symbol: GraphNodeData;
  isFocused: boolean;
  isHighlighted: boolean;
  isDimmed: boolean;
}

export type CodeGraphFlowNode = Node<CustomGraphNodePayload, "codeSymbol">;

const TYPE_STYLES: Record<
  string,
  { accent: string; text: string; icon: typeof Box }
> = {
  module: {
    accent: "border-l-sky-400",
    text: "text-sky-300",
    icon: FileCode2,
  },
  class: {
    accent: "border-l-amber-400",
    text: "text-amber-300",
    icon: Box,
  },
  function: {
    accent: "border-l-indigo-400",
    text: "text-indigo-300",
    icon: FunctionSquare,
  },
  method: {
    accent: "border-l-violet-400",
    text: "text-violet-300",
    icon: Braces,
  },
};

export function GraphNodeCard({
  data,
  selected,
}: NodeProps<CodeGraphFlowNode>) {
  const { symbol, isFocused, isHighlighted, isDimmed } = data;
  const style = TYPE_STYLES[symbol.symbol_type.toLowerCase()] ?? TYPE_STYLES.function;
  const Icon = symbol.is_test ? FlaskConical : style.icon;

  return (
    <div
      className={`w-[220px] rounded-lg border border-l-[3px] bg-zinc-900/95 px-3 py-2 shadow-md transition-all ${
        style.accent
      } ${
        selected || isFocused
          ? "border-indigo-400 ring-2 ring-indigo-500/40 bg-zinc-900"
          : isHighlighted
            ? "border-zinc-500 bg-zinc-900"
            : "border-zinc-800 hover:border-zinc-600"
      } ${isDimmed ? "opacity-25" : "opacity-100"}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!w-1.5 !h-1.5 !bg-zinc-500 !border-zinc-900"
      />

      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 min-w-0">
          <Icon className={`w-3.5 h-3.5 shrink-0 ${symbol.is_test ? "text-emerald-400" : style.text}`} />
          <span
            className="text-xs font-semibold font-mono text-zinc-100 truncate"
            title={symbol.qualified_name}
          >
            {symbol.name}
          </span>
        </div>
        <span className="text-[10px] font-mono text-zinc-500 uppercase shrink-0">
          {symbol.is_test ? "test" : symbol.symbol_type.slice(0, 4)}
        </span>
      </div>

      <div
        className="text-[10px] font-mono text-zinc-500 truncate mt-1"
        title={`${symbol.file_path}:L${symbol.start_line}-L${symbol.end_line}`}
      >
        {symbol.file_path}:{symbol.start_line}
      </div>

      <Handle
        type="source"
        position={Position.Right}
        className="!w-1.5 !h-1.5 !bg-indigo-400 !border-zinc-900"
      />
    </div>
  );
}
