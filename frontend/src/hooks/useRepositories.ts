import { useCallback, useEffect, useState } from "react";
import { api } from "../services/api";
import type { Repository } from "../types/api";

export function useRepositories() {
  const [repositories, setRepositories] = useState<Repository[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const data = await api.listRepositories();
      setRepositories(data.items);
      setError(null);
      setSelectedRepoId((prev) => {
        if (prev && data.items.some((r) => r.id === prev)) return prev;
        const completed = data.items.find((r) => r.status === "completed");
        return completed?.id ?? data.items[0]?.id ?? null;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load repositories");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  // Poll repositories that are pending or processing
  useEffect(() => {
    const activeRepos = repositories.filter(
      (r) => r.status === "pending" || r.status === "processing"
    );
    if (activeRepos.length === 0) return;

    const timer = window.setInterval(() => {
      void (async () => {
        try {
          const updates = await Promise.all(
            activeRepos.map((r) => api.getIndexingStatus(r.id))
          );
          let shouldReload = false;
          setRepositories((prev) =>
            prev.map((repo) => {
              const st = updates.find((u) => u.repository_id === repo.id);
              if (!st) return repo;
              if (st.status !== repo.status) shouldReload = true;
              return {
                ...repo,
                status: st.status,
                file_count: st.file_count,
                symbol_count: st.symbol_count,
                edge_count: st.edge_count,
                error_message: st.error_message,
              };
            })
          );
          if (shouldReload) {
            await refresh();
          }
        } catch {
          // Ignore transient polling error; main list handles connectivity
        }
      })();
    }, 2000);

    return () => window.clearInterval(timer);
  }, [repositories, refresh]);

  const selectedRepo =
    repositories.find((r) => r.id === selectedRepoId) ?? null;

  return {
    repositories,
    selectedRepo,
    selectedRepoId,
    setSelectedRepoId,
    loading,
    error,
    refresh,
  };
}
