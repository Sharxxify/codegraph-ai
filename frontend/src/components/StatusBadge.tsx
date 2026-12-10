import { CheckCircle2, Clock, Loader2, XCircle } from "lucide-react";
import type { RepoStatus } from "../types/api";

export function StatusBadge({ status }: { status: RepoStatus | string }) {
  switch (status) {
    case "completed":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 px-2.5 py-0.5 text-xs font-medium text-emerald-400">
          <CheckCircle2 className="w-3.5 h-3.5" />
          Completed
        </span>
      );
    case "processing":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-500/10 border border-indigo-500/30 px-2.5 py-0.5 text-xs font-medium text-indigo-300">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          Indexing
        </span>
      );
    case "pending":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-500/10 border border-amber-500/30 px-2.5 py-0.5 text-xs font-medium text-amber-300">
          <Clock className="w-3.5 h-3.5" />
          Pending
        </span>
      );
    case "failed":
      return (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-red-500/10 border border-red-500/30 px-2.5 py-0.5 text-xs font-medium text-red-400">
          <XCircle className="w-3.5 h-3.5" />
          Failed
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center rounded-full bg-zinc-800 border border-zinc-700 px-2.5 py-0.5 text-xs font-medium text-zinc-300">
          {status}
        </span>
      );
  }
}

export function SymbolTypeBadge({
  symbolType,
  isTest = false,
}: {
  symbolType: string;
  isTest?: boolean;
}) {
  const palette: Record<string, string> = {
    module: "bg-sky-500/10 text-sky-300 border-sky-500/30",
    class: "bg-amber-500/10 text-amber-300 border-amber-500/30",
    function: "bg-indigo-500/10 text-indigo-300 border-indigo-500/30",
    method: "bg-violet-500/10 text-violet-300 border-violet-500/30",
  };
  const cls =
    palette[symbolType.toLowerCase()] ||
    "bg-zinc-800 text-zinc-300 border-zinc-700";

  return (
    <span className="inline-flex items-center gap-1">
      <span
        className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-mono uppercase tracking-wide ${cls}`}
      >
        {symbolType}
      </span>
      {isTest && (
        <span className="inline-flex items-center rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-mono uppercase text-emerald-300">
          test
        </span>
      )}
    </span>
  );
}
