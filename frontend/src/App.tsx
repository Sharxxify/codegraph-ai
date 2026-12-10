import { useState } from "react";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { LayoutShell } from "./components/LayoutShell";
import { SourceInspectorDrawer } from "./components/SourceInspectorDrawer";
import { useHealth } from "./hooks/useHealth";
import { useRepositories } from "./hooks/useRepositories";
import { AssistantPage } from "./pages/AssistantPage";
import { DashboardPage } from "./pages/DashboardPage";
import { GraphPage } from "./pages/GraphPage";
import { ImpactPage } from "./pages/ImpactPage";
import { InsightsPage } from "./pages/InsightsPage";
import { RepositoriesPage } from "./pages/RepositoriesPage";
import type { AppView, SourceInspectionTarget } from "./types/api";

function CodeGraphApp() {
  const [activeView, setActiveView] = useState<AppView>("dashboard");
  const [graphFocusSymbolId, setGraphFocusSymbolId] = useState<string | null>(
    null
  );
  const [impactSymbolId, setImpactSymbolId] = useState<string | null>(null);
  const [inspectTarget, setInspectTarget] =
    useState<SourceInspectionTarget | null>(null);

  const {
    health,
    error: healthError,
    refresh: refreshHealth,
  } = useHealth();
  const {
    repositories,
    selectedRepo,
    selectedRepoId,
    setSelectedRepoId,
    loading: reposLoading,
    error: reposError,
    refresh: refreshRepos,
  } = useRepositories();

  function handleSelectRepo(repoId: string) {
    setSelectedRepoId(repoId);
    setGraphFocusSymbolId(null);
    setImpactSymbolId(null);
    setInspectTarget(null);
  }

  function handleOpenInGraph(symbolId: string) {
    setGraphFocusSymbolId(symbolId);
    setActiveView("graph");
  }

  function handleAnalyzeImpact(symbolId: string) {
    setImpactSymbolId(symbolId);
    setActiveView("impact");
  }

  return (
    <>
      <LayoutShell
        activeView={activeView}
        onNavigate={setActiveView}
        repositories={repositories}
        selectedRepo={selectedRepo}
        onSelectRepo={handleSelectRepo}
        health={health}
        healthError={healthError}
        onRefreshHealth={() => void refreshHealth()}
      >
        {activeView === "dashboard" && (
          <DashboardPage
            repo={selectedRepo}
            onNavigate={setActiveView}
            onInspectSource={setInspectTarget}
            onRefreshRepos={refreshRepos}
          />
        )}

        {activeView === "repositories" && (
          <RepositoriesPage
            repositories={repositories}
            selectedRepoId={selectedRepoId}
            loading={reposLoading}
            error={reposError}
            onSelectRepo={handleSelectRepo}
            onRefresh={refreshRepos}
            onNavigate={setActiveView}
          />
        )}

        {activeView === "graph" && (
          <GraphPage
            repo={selectedRepo}
            focusedSymbolId={graphFocusSymbolId}
            onFocusSymbolChange={setGraphFocusSymbolId}
            onInspectSource={setInspectTarget}
            onAnalyzeImpact={handleAnalyzeImpact}
          />
        )}

        {activeView === "assistant" && (
          <AssistantPage
            repo={selectedRepo}
            onInspectSource={setInspectTarget}
            onOpenInGraph={handleOpenInGraph}
          />
        )}

        {activeView === "impact" && (
          <ImpactPage
            repo={selectedRepo}
            initialSymbolId={impactSymbolId}
            onInspectSource={setInspectTarget}
            onOpenInGraph={handleOpenInGraph}
          />
        )}

        {activeView === "insights" && (
          <InsightsPage
            repo={selectedRepo}
            onInspectSource={setInspectTarget}
            onOpenInGraph={handleOpenInGraph}
          />
        )}
      </LayoutShell>

      <SourceInspectorDrawer
        repoId={selectedRepo?.id ?? null}
        target={inspectTarget}
        onClose={() => setInspectTarget(null)}
        onOpenInGraph={handleOpenInGraph}
        onAnalyzeImpact={handleAnalyzeImpact}
      />
    </>
  );
}

export default function App() {
  return (
    <ErrorBoundary>
      <CodeGraphApp />
    </ErrorBoundary>
  );
}
