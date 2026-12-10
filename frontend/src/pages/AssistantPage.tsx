import { useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Bot,
  ChevronDown,
  ChevronRight,
  FileCode2,
  Network,
  Send,
  Trash2,
} from "lucide-react";
import { api } from "../services/api";
import type {
  AskResponse,
  CitationItem,
  Repository,
  SourceInspectionTarget,
} from "../types/api";
import { EmptyState, ErrorBanner } from "../components/UiPrimitives";

interface AssistantPageProps {
  repo: Repository | null;
  onInspectSource: (target: SourceInspectionTarget) => void;
  onOpenInGraph: (symbolId: string) => void;
}

interface ChatTurn {
  id: string;
  question: string;
  response?: AskResponse;
  error?: string;
  loading?: boolean;
}

const STARTER_QUESTIONS = [
  "Where is authentication implemented?",
  "What happens when a user places an order?",
  "Which functions call calculate_price?",
  "Are there circular dependencies between modules?",
];

export function AssistantPage({
  repo,
  onInspectSource,
  onOpenInGraph,
}: AssistantPageProps) {
  const [chatsByRepo, setChatsByRepo] = useState<Record<string, ChatTurn[]>>({});
  const [question, setQuestion] = useState("");
  const [expandedEvidence, setExpandedEvidence] = useState<Record<string, boolean>>({});

  if (!repo || repo.status !== "completed") {
    return (
      <EmptyState
        icon={<Bot className="w-6 h-6" />}
        title="AI Code Assistant Unavailable"
        description="Select a completed repository to ask grounded natural-language questions powered by GraphRAG and local Ollama."
      />
    );
  }

  const turns = chatsByRepo[repo.id] ?? [];
  const isGenerating = turns.some((t) => t.loading);

  async function submitQuestion(text: string) {
    if (!repo || !text.trim() || isGenerating) return;
    const clean = text.trim();
    const turnId = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

    setQuestion("");
    setChatsByRepo((prev) => ({
      ...prev,
      [repo.id]: [...(prev[repo.id] ?? []), { id: turnId, question: clean, loading: true }],
    }));

    try {
      const res = await api.askQuestion(repo.id, { question: clean, top_k: 8 });
      setChatsByRepo((prev) => ({
        ...prev,
        [repo.id]: (prev[repo.id] ?? []).map((t) =>
          t.id === turnId ? { ...t, loading: false, response: res } : t
        ),
      }));
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to answer question";
      setChatsByRepo((prev) => ({
        ...prev,
        [repo.id]: (prev[repo.id] ?? []).map((t) =>
          t.id === turnId ? { ...t, loading: false, error: msg } : t
        ),
      }));
    }
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    void submitQuestion(question);
  }

  function openCitation(c: CitationItem) {
    onInspectSource({
      filePath: c.file_path,
      startLine: c.start_line,
      endLine: c.end_line,
      symbolId: c.symbol_id,
      title: c.label,
    });
  }

  return (
    <div className="max-w-5xl mx-auto h-[calc(100vh-118px)] flex flex-col gap-4">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-zinc-100">AI Code Assistant</h2>
          <p className="text-xs text-zinc-400">
            Evidence-grounded answers from{" "}
            <span className="font-mono text-zinc-200">{repo.name}</span> using semantic/lexical search, graph expansion, and local Ollama.
          </p>
        </div>
        {turns.length > 0 && (
          <button
            type="button"
            onClick={() =>
              setChatsByRepo((prev) => ({ ...prev, [repo.id]: [] }))
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 hover:bg-zinc-900 px-3 py-1.5 text-xs text-zinc-400 hover:text-zinc-100 cursor-pointer"
          >
            <Trash2 className="w-3.5 h-3.5" />
            Clear Chat
          </button>
        )}
      </div>

      {/* Messages area */}
      <div className="flex-1 overflow-y-auto space-y-5 pr-1">
        {turns.length === 0 ? (
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/40 p-6 space-y-4">
            <div className="flex items-center gap-2.5 text-zinc-200">
              <Bot className="w-5 h-5 text-indigo-400" />
              <span className="text-sm font-semibold">
                Ask anything about {repo.name}
              </span>
            </div>
            <p className="text-xs text-zinc-400">
              Every answer includes verified file/line citations and the underlying graph relationships used to assemble context.
            </p>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {STARTER_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => void submitQuestion(q)}
                  className="text-left rounded-lg border border-zinc-800 bg-zinc-950 hover:border-indigo-500/40 px-3 py-2.5 text-xs text-zinc-300 transition-colors cursor-pointer"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          turns.map((turn) => {
            const res = turn.response;
            const showEv = Boolean(expandedEvidence[turn.id]);
            const insufficient = Boolean(
              res?.retrieval_metadata?.insufficient_evidence
            );
            const ollamaWarn = res?.answer?.startsWith("⚠️ LLM unavailable");

            return (
              <div key={turn.id} className="space-y-3">
                {/* User prompt */}
                <div className="flex justify-end">
                  <div className="max-w-2xl rounded-xl bg-indigo-600/20 border border-indigo-500/30 px-4 py-2.5 text-sm text-zinc-100">
                    {turn.question}
                  </div>
                </div>

                {/* Assistant response */}
                <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 space-y-4">
                  {turn.loading && (
                    <div className="text-xs text-zinc-400 animate-pulse flex items-center gap-2">
                      <Bot className="w-4 h-4 text-indigo-400" />
                      Retrieving code evidence, traversing dependency graph, and querying Ollama...
                    </div>
                  )}

                  {turn.error && <ErrorBanner message={turn.error} />}

                  {res && (
                    <>
                      {(insufficient || ollamaWarn) && (
                        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200 flex items-center gap-2">
                          <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                          <span>
                            {insufficient
                              ? "Insufficient indexed evidence matched this question."
                              : "Local Ollama generation failed — showing retrieved evidence below."}
                          </span>
                        </div>
                      )}

                      {/* Formatted answer with fenced code blocks */}
                      <FormattedAnswer
                        text={res.answer}
                        citations={res.citations}
                        onCitationClick={openCitation}
                      />

                      {/* Verified Citation Pills */}
                      {res.citations.length > 0 && (
                        <div className="pt-2 border-t border-zinc-800/80 space-y-2">
                          <div className="text-[11px] uppercase tracking-wider text-zinc-500 font-semibold">
                            Verified Citations (Click to inspect source)
                          </div>
                          <div className="flex flex-wrap gap-2">
                            {res.citations.map((cit) => (
                              <div
                                key={cit.chunk_id}
                                className="inline-flex items-center rounded-md border border-zinc-700 bg-zinc-950 overflow-hidden text-xs"
                              >
                                <button
                                  type="button"
                                  onClick={() => openCitation(cit)}
                                  className="inline-flex items-center gap-1.5 px-2.5 py-1 text-indigo-300 hover:bg-zinc-800 font-mono cursor-pointer"
                                >
                                  <FileCode2 className="w-3 h-3" />
                                  <span>
                                    [{cit.index}] {cit.label}
                                  </span>
                                </button>
                                {cit.symbol_id && (
                                  <button
                                    type="button"
                                    title="Open symbol in Graph"
                                    onClick={() => onOpenInGraph(cit.symbol_id!)}
                                    className="px-2 py-1 border-l border-zinc-800 text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800 cursor-pointer"
                                  >
                                    <Network className="w-3 h-3" />
                                  </button>
                                )}
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Collapsible Evidence & Graph Context */}
                      <div className="pt-1">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedEvidence((prev) => ({
                              ...prev,
                              [turn.id]: !showEv,
                            }))
                          }
                          className="inline-flex items-center gap-1.5 text-xs text-zinc-400 hover:text-zinc-200 cursor-pointer"
                        >
                          {showEv ? (
                            <ChevronDown className="w-3.5 h-3.5" />
                          ) : (
                            <ChevronRight className="w-3.5 h-3.5" />
                          )}
                          Inspect Retrieved Evidence ({res.evidence.length} chunks,{" "}
                          {res.graph_context.length} graph edges · model:{" "}
                          {res.retrieval_metadata.model})
                        </button>

                        {showEv && (
                          <div className="mt-3 space-y-3">
                            {res.graph_context.length > 0 && (
                              <div className="rounded-lg border border-zinc-800 bg-zinc-950 p-3 space-y-1.5">
                                <div className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500">
                                  Graph Relationships Expanded
                                </div>
                                <ul className="space-y-1 text-xs font-mono text-zinc-300">
                                  {res.graph_context.map((rel, i) => (
                                    <li key={i}>
                                      <span className="text-indigo-400">
                                        {rel.relationship_type}
                                      </span>
                                      : {rel.source?.qualified_name} →{" "}
                                      {rel.target?.qualified_name}
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            )}

                            {res.evidence.map((ev, idx) => (
                              <div
                                key={ev.chunk_id}
                                className="rounded-lg border border-zinc-800 bg-zinc-950 p-3 space-y-1.5"
                              >
                                <div className="flex items-center justify-between text-xs font-mono">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      onInspectSource({
                                        filePath: ev.file_path,
                                        startLine: ev.start_line,
                                        endLine: ev.end_line,
                                        symbolId: ev.symbol_id,
                                      })
                                    }
                                    className="text-indigo-300 hover:underline cursor-pointer"
                                  >
                                    [{idx + 1}] {ev.file_path}:L{ev.start_line}–L
                                    {ev.end_line}
                                  </button>
                                  <span className="text-zinc-500">
                                    score {ev.score}
                                  </span>
                                </div>
                                <pre className="text-[11px] font-mono text-zinc-400 overflow-x-auto whitespace-pre">
                                  {ev.source_text}
                                </pre>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Question Input */}
      <form
        onSubmit={handleFormSubmit}
        className="rounded-xl border border-zinc-800 bg-zinc-900 p-2.5 flex items-center gap-2"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={isGenerating}
          placeholder={`Ask a question about ${repo.name}...`}
          className="flex-1 bg-transparent px-2 py-1.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
        />
        <button
          type="submit"
          disabled={isGenerating || !question.trim()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 px-4 py-2 text-xs font-semibold text-white transition-colors cursor-pointer"
        >
          <Send className="w-3.5 h-3.5" />
          Ask
        </button>
      </form>
    </div>
  );
}

function FormattedAnswer({
  text,
  citations,
  onCitationClick,
}: {
  text: string;
  citations: CitationItem[];
  onCitationClick: (c: CitationItem) => void;
}) {
  // Split fenced code blocks cleanly while preserving inline formatting & [N] citations
  const segments = text.split(/(```[\s\S]*?```)/g);

  return (
    <div className="space-y-2.5 text-sm text-zinc-200 leading-relaxed">
      {segments.map((seg, i) => {
        if (seg.startsWith("```") && seg.endsWith("```")) {
          const inner = seg.slice(3, -3);
          const firstNewline = inner.indexOf("\n");
          const codeBody =
            firstNewline >= 0 ? inner.slice(firstNewline + 1) : inner;
          return (
            <pre
              key={i}
              className="rounded-lg border border-zinc-800 bg-zinc-950 p-3 text-xs font-mono text-zinc-200 overflow-x-auto"
            >
              <code>{codeBody.trim()}</code>
            </pre>
          );
        }

        // Render inline code `...`, [N], and [path:Lstart-Lend] citations
        const tokens = seg.split(/(`[^`]+`|\[\d+\]|\[[^\]]+:L\d+(?:-L\d+)?\])/g);
        return (
          <p key={i} className="whitespace-pre-wrap">
            {tokens.map((tok, j) => {
              if (tok.startsWith("`") && tok.endsWith("`")) {
                return (
                  <code
                    key={j}
                    className="rounded bg-zinc-800 px-1.5 py-0.5 text-xs font-mono text-indigo-200"
                  >
                    {tok.slice(1, -1)}
                  </code>
                );
              }
              const citMatch = /^\[(\d+)\]$/.exec(tok);
              if (citMatch) {
                const idx = Number(citMatch[1]);
                const cit = citations.find((c) => c.index === idx);
                if (cit) {
                  return (
                    <button
                      key={j}
                      type="button"
                      onClick={() => onCitationClick(cit)}
                      title={`Inspect ${cit.label}`}
                      className="inline-flex items-center mx-0.5 rounded bg-indigo-500/20 border border-indigo-500/40 px-1.5 py-0.5 text-[11px] font-mono text-indigo-300 hover:bg-indigo-500/30 cursor-pointer"
                    >
                      [{idx}]
                    </button>
                  );
                }
              }
              const fileCitMatch = /^\[([^\]]+):L(\d+)(?:-L(\d+))?\]$/.exec(tok);
              if (fileCitMatch) {
                const fileName = fileCitMatch[1];
                const cit = citations.find(
                  (c) =>
                    c.file_path === fileName ||
                    c.file_path.endsWith(`/${fileName}`)
                );
                if (cit) {
                  return (
                    <button
                      key={j}
                      type="button"
                      onClick={() => onCitationClick(cit)}
                      title={`Inspect ${cit.label}`}
                      className="inline-flex items-center mx-0.5 rounded bg-indigo-500/20 border border-indigo-500/40 px-1.5 py-0.5 text-[11px] font-mono text-indigo-300 hover:bg-indigo-500/30 cursor-pointer"
                    >
                      {tok}
                    </button>
                  );
                }
              }
              return <span key={j}>{tok}</span>;
            })}
          </p>
        );
      })}
    </div>
  );
}
