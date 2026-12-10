import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { Box, Braces, FileCode2, FlaskConical, FunctionSquare } from "lucide-react";
import type { GraphNodeData } from "../../types/api";

export interface CustomGraphNodePayload extends Record<string, unknown> {
  symbol: GraphNodeData;
  variant: "radial-center" | "radial-outer" | "layered";
  side?: "left" | "right";
  stepLabel?: string;
  relationTag?: string;
  isFocused: boolean;
  isHighlighted: boolean;
  isDimmed: boolean;
}

export type CodeGraphFlowNode = Node<CustomGraphNodePayload, "codeSymbol">;

const TYPE_STYLES: Record<
  string,
  { accent: string; ring: string; glow: string; text: string; icon: typeof Box }
> = {
  module: {
    accent: "border-l-sky-400",
    ring: "border-sky-400",
    glow: "shadow-sky-500/20",
    text: "text-sky-300",
    icon: FileCode2,
  },
  class: {
    accent: "border-l-amber-400",
    ring: "border-amber-400",
    glow: "shadow-amber-500/20",
    text: "text-amber-300",
    icon: Box,
  },
  function: {
    accent: "border-l-indigo-400",
    ring: "border-indigo-400",
    glow: "shadow-indigo-500/20",
    text: "text-indigo-300",
    icon: FunctionSquare,
  },
  method: {
    accent: "border-l-violet-400",
    ring: "border-violet-400",
    glow: "shadow-violet-500/20",
    text: "text-violet-300",
    icon: Braces,
  },
};

export function GraphNodeCard({
  data,
  selected,
}: NodeProps<CodeGraphFlowNode>) {
  const {
    symbol,
    variant,
    side = "right",
    relationTag,
    isFocused,
    isHighlighted,
    isDimmed,
  } = data;

  const style = TYPE_STYLES[symbol.symbol_type.toLowerCase()] ?? TYPE_STYLES.function;
  const Icon = symbol.is_test ? FlaskConical : style.icon;
  const iconColor = symbol.is_test ? "text-emerald-400" : style.text;
  const ringColor = symbol.is_test ? "border-emerald-400" : style.ring;

  if (variant === "radial-center") {
    return (
      <div
        className={`relative w-32 h-32 rounded-full border-[3px] ${ringColor} bg-zinc-900 shadow-2xl ${
          style.glow
        } flex flex-col items-center justify-center p-3 text-center transition-all ${
          selected ? "ring-4 ring-indigo-500/35" : "hover:scale-[1.03]"
        }`}
      >
        <Handle
          type="target"
          position={Position.Left}
          style={{ left: "50%", top: "50%", transform: "translate(-50%, -50%)", opacity: 0, pointerEvents: "none" }}
        />
        <Handle
          type="source"
          position={Position.Right}
          style={{ left: "50%", top: "50%", transform: "translate(-50%, -50%)", opacity: 0, pointerEvents: "none" }}
        />

        <div className="w-24 h-24 rounded-full bg-zinc-950/90 border border-zinc-800 flex flex-col items-center justify-center px-2 gap-1">
          <Icon className={`w-5 h-5 ${iconColor}`} />
          <span
            className="text-xs font-bold font-mono text-zinc-100 leading-tight truncate max-w-[82px]"
            title={symbol.qualified_name}
          >
            {symbol.name}
          </span>
          <span className="text-[9px] font-mono uppercase tracking-wider text-zinc-400">
            {symbol.is_test ? "test" : symbol.symbol_type}
          </span>
        </div>
      </div>
    );
  }

  if (variant === "radial-outer") {
    const isLeft = side === "left";
    return (
      <div
        className={`relative w-20 h-20 flex items-center justify-center transition-all ${
          isDimmed ? "opacity-25" : "opacity-100"
        }`}
      >
        <Handle
          type="target"
          position={Position.Left}
          style={{ left: "50%", top: "50%", transform: "translate(-50%, -50%)", opacity: 0, pointerEvents: "none" }}
        />
        <Handle
          type="source"
          position={Position.Right}
          style={{ left: "50%", top: "50%", transform: "translate(-50%, -50%)", opacity: 0, pointerEvents: "none" }}
        />

        {/* Circular icon badge */}
        <div
          className={`w-20 h-20 rounded-full border-[2.5px] ${ringColor} bg-zinc-900 shadow-lg flex items-center justify-center transition-transform ${
            selected || isHighlighted
              ? "ring-4 ring-indigo-500/35 scale-105"
              : "hover:scale-105"
          }`}
        >
          <div className="w-14 h-14 rounded-full bg-zinc-950 border border-zinc-800 flex items-center justify-center">
            <Icon className={`w-5 h-5 ${iconColor}`} />
          </div>
        </div>

        {/* Clean side caption positioned outside the ring */}
        <div
          className={`absolute top-1/2 -translate-y-1/2 w-44 pointer-events-none select-none ${
            isLeft
              ? "right-[92px] text-right"
              : "left-[92px] text-left"
          }`}
        >
          <div
            className="text-xs font-semibold font-mono text-zinc-100 truncate"
            title={symbol.qualified_name}
          >
            {symbol.name}
          </div>
          <div className="text-[10px] font-mono text-zinc-400 truncate mt-0.5">
            {relationTag ? `${relationTag} · ` : ""}
            {symbol.file_path}:{symbol.start_line}
          </div>
        </div>
      </div>
    );
  }

  // Fallback compact rectangular card for Layered multi-node view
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
          <Icon className={`w-3.5 h-3.5 shrink-0 ${iconColor}`} />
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
