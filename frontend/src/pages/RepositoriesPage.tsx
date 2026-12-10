import { useRef, useState, type DragEvent, type FormEvent } from "react";
import {
  Check,
  FolderGit2,
  GitBranch,
  RefreshCw,
  Trash2,
  Upload,
} from "lucide-react";
import { api } from "../services/api";
import type { AppView, Repository } from "../types/api";
import { StatusBadge } from "../components/StatusBadge";
import { ErrorBanner, LoadingSkeleton } from "../components/UiPrimitives";

interface RepositoriesPageProps {
  repositories: Repository[];
  selectedRepoId: string | null;
  loading: boolean;
  error: string | null;
  onSelectRepo: (repoId: string) => void;
  onRefresh: () => Promise<void>;
  onNavigate: (view: AppView) => void;
}

export function RepositoriesPage({
  repositories,
  selectedRepoId,
  loading,
  error,
  onSelectRepo,
  onRefresh,
  onNavigate,
}: RepositoriesPageProps) {
  const [gitUrl, setGitUrl] = useState("");
  const [repoName, setRepoName] = useState("");
  const [submittingGit, setSubmittingGit] = useState(false);

  const [uploadingZip, setUploadingZip] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [actionError, setActionError] = useState<string | null>(null);
  const [busyRepoId, setBusyRepoId] = useState<string | null>(null);

  async function handleGitSubmit(e: FormEvent) {
    e.preventDefault();
    if (!gitUrl.trim()) return;
    setSubmittingGit(true);
    setActionError(null);
    try {
      const created = await api.createGitRepository({
        url: gitUrl.trim(),
        name: repoName.trim() || undefined,
      });
      setGitUrl("");
      setRepoName("");
      onSelectRepo(created.id);
      await onRefresh();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to register Git repository"
      );
    } finally {
      setSubmittingGit(false);
    }
  }

  async function handleZipUpload(file: File) {
    if (!file.name.toLowerCase().endsWith(".zip")) {
      setActionError("Please select a .zip archive file.");
      return;
    }
    setUploadingZip(true);
    setActionError(null);
    try {
      const created = await api.uploadZipRepository(file);
      onSelectRepo(created.id);
      await onRefresh();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "ZIP upload failed"
      );
    } finally {
      setUploadingZip(false);
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void handleZipUpload(file);
  }

  async function handleRetry(repoId: string) {
    setBusyRepoId(repoId);
    setActionError(null);
    try {
      await api.reindexRepository(repoId);
      await onRefresh();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to retry indexing"
      );
    } finally {
      setBusyRepoId(null);
    }
  }

  async function handleDelete(repo: Repository) {
    if (!window.confirm(`Delete "${repo.name}" and all indexed graph/symbol data?`)) {
      return;
    }
    setBusyRepoId(repo.id);
    setActionError(null);
    try {
      await api.deleteRepository(repo.id);
      await onRefresh();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Failed to delete repository"
      );
    } finally {
      setBusyRepoId(null);
    }
  }

  return (
    <div className="space-y-6 max-w-6xl mx-auto">
      <div>
        <h2 className="text-xl font-bold text-zinc-100">
          Repositories & Ingestion
        </h2>
        <p className="text-sm text-zinc-400">
          Index a public Git repository or upload a local ZIP archive containing Python or TypeScript/JavaScript source code.
        </p>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => void onRefresh()} />}
      {actionError && <ErrorBanner message={actionError} />}

      {/* Ingestion Cards */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Git URL Form */}
        <form
          onSubmit={(e) => void handleGitSubmit(e)}
          className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-5 space-y-4"
        >
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-indigo-500/15 border border-indigo-500/30 text-indigo-400">
              <GitBranch className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-zinc-100">
                Clone Public Git Repository
              </h3>
              <p className="text-xs text-zinc-400">
                Uses shallow clone without executing repository scripts.
              </p>
            </div>
          </div>

          <div className="space-y-3">
            <div>
              <label
                htmlFor="git-url-input"
                className="block text-xs font-medium text-zinc-300 mb-1"
              >
                Repository URL
              </label>
              <input
                id="git-url-input"
                type="url"
                required
                value={gitUrl}
                onChange={(e) => setGitUrl(e.target.value)}
                placeholder="https://github.com/org/repo.git"
                className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
              />
            </div>

            <div>
              <label
                htmlFor="repo-name-input"
                className="block text-xs font-medium text-zinc-300 mb-1"
              >
                Display Name (optional)
              </label>
              <input
                id="repo-name-input"
                type="text"
                value={repoName}
                onChange={(e) => setRepoName(e.target.value)}
                placeholder="Derived from URL if omitted"
                className="w-full rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-100 placeholder:text-zinc-600 focus:outline-none focus:ring-2 focus:ring-indigo-500/40"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submittingGit || !gitUrl.trim()}
            className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 py-2 text-sm font-medium text-white transition-colors cursor-pointer"
          >
            {submittingGit ? "Submitting..." : "Clone & Index Repository"}
          </button>
        </form>

        {/* ZIP Upload Card */}
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-5 flex flex-col justify-between gap-4">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-sky-500/15 border border-sky-500/30 text-sky-400">
              <Upload className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-semibold text-zinc-100">
                Upload ZIP Archive
              </h3>
              <p className="text-xs text-zinc-400">
                Validates archive paths against traversal and skips binary/build directories.
              </p>
            </div>
          </div>

          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={onDrop}
            onClick={() => fileInputRef.current?.click()}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") fileInputRef.current?.click();
            }}
            className={`flex-1 min-h-[132px] rounded-xl border-2 border-dashed flex flex-col items-center justify-center p-4 text-center transition-colors cursor-pointer ${
              dragActive
                ? "border-indigo-400 bg-indigo-500/10"
                : "border-zinc-700 hover:border-zinc-500 bg-zinc-950/60"
            }`}
          >
            <Upload className="w-6 h-6 text-zinc-400 mb-2" />
            <p className="text-sm text-zinc-200 font-medium">
              {uploadingZip
                ? "Uploading & starting indexer..."
                : "Drop a .zip file here, or click to browse"}
            </p>
            <p className="text-xs text-zinc-500 mt-1">
              Supports Python (.py) and TypeScript/JavaScript (.ts, .tsx, .js, .jsx)
            </p>
            <input
              ref={fileInputRef}
              type="file"
              accept=".zip"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleZipUpload(file);
                e.target.value = "";
              }}
            />
          </div>
        </div>
      </div>

      {/* Repository Table */}
      <section className="rounded-xl border border-zinc-800 bg-zinc-900/40 overflow-hidden">
        <div className="px-5 py-3.5 border-b border-zinc-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FolderGit2 className="w-4 h-4 text-zinc-400" />
            <h3 className="text-sm font-semibold text-zinc-100">
              Indexed Repositories ({repositories.length})
            </h3>
          </div>
          <button
            type="button"
            onClick={() => void onRefresh()}
            className="inline-flex items-center gap-1.5 text-xs text-zinc-400 hover:text-zinc-100 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
        </div>

        {loading ? (
          <div className="p-5">
            <LoadingSkeleton rows={3} />
          </div>
        ) : repositories.length === 0 ? (
          <div className="p-8 text-center text-sm text-zinc-500">
            No repositories yet. Clone a Git repository or upload a ZIP archive above.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-zinc-950/70 text-xs uppercase tracking-wider text-zinc-500 border-b border-zinc-800">
                <tr>
                  <th className="px-5 py-3">Repository</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Files</th>
                  <th className="px-4 py-3">Symbols</th>
                  <th className="px-4 py-3">Edges</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-800/70">
                {repositories.map((repo) => {
                  const isSelected = repo.id === selectedRepoId;
                  const busy = busyRepoId === repo.id;
                  return (
                    <tr
                      key={repo.id}
                      className={
                        isSelected ? "bg-indigo-500/5" : "hover:bg-zinc-900/60"
                      }
                    >
                      <td className="px-5 py-3">
                        <div className="font-medium text-zinc-100 flex items-center gap-2">
                          <span>{repo.name}</span>
                          <span className="text-[10px] font-mono uppercase rounded bg-zinc-800 px-1.5 py-0.5 text-zinc-400">
                            {repo.source_type}
                          </span>
                        </div>
                        {repo.source_url && (
                          <div className="text-xs font-mono text-zinc-500 truncate max-w-xs">
                            {repo.source_url}
                          </div>
                        )}
                        {repo.error_message && (
                          <div className="text-xs text-red-400 mt-1 max-w-md break-words">
                            {repo.error_message}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={repo.status} />
                      </td>
                      <td className="px-4 py-3 font-mono text-zinc-300">
                        {repo.file_count}
                      </td>
                      <td className="px-4 py-3 font-mono text-zinc-300">
                        {repo.symbol_count}
                      </td>
                      <td className="px-4 py-3 font-mono text-zinc-300">
                        {repo.edge_count}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => {
                              onSelectRepo(repo.id);
                              if (repo.status === "completed") {
                                onNavigate("dashboard");
                              }
                            }}
                            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                              isSelected
                                ? "bg-indigo-500/20 text-indigo-300 border border-indigo-500/40"
                                : "bg-zinc-800 hover:bg-zinc-700 text-zinc-200"
                            }`}
                          >
                            {isSelected && <Check className="w-3 h-3" />}
                            {isSelected ? "Active" : "Open"}
                          </button>

                          <button
                            type="button"
                            disabled={busy || repo.status === "processing"}
                            onClick={() => void handleRetry(repo.id)}
                            title="Re-index / Retry"
                            className="p-1.5 rounded-md border border-zinc-800 hover:bg-zinc-800 text-zinc-400 hover:text-zinc-100 disabled:opacity-40 cursor-pointer"
                          >
                            <RefreshCw
                              className={`w-3.5 h-3.5 ${busy ? "animate-spin" : ""}`}
                            />
                          </button>

                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleDelete(repo)}
                            title="Delete repository"
                            className="p-1.5 rounded-md border border-zinc-800 hover:border-red-500/40 hover:bg-red-500/10 text-zinc-400 hover:text-red-400 disabled:opacity-40 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
