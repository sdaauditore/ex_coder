import { AlertTriangle, CircleX, Database, GitBranch, ShieldCheck } from "lucide-react";
import type { HealthState } from "../hooks/useBackendHealth";
import type { BackendHealth } from "../services/health";
import { useIDE } from "../state/IDEContext";

interface StatusBarProps {
  healthState: HealthState;
  healthData: BackendHealth | null;
}

export function StatusBar({ healthState, healthData }: StatusBarProps) {
  const { state, activeProject, gitChanges, dispatch } = useIDE();
  const activeTab = state.groups[state.activeGroup].activeTab;
  const activeFile = activeTab ? activeProject.files[activeTab] : null;
  const cursor = state.cursors[state.activeGroup];

  const errorCount = state.problems.filter((p) => p.severity === "error").length;
  const warnCount = state.problems.filter((p) => p.severity === "warning").length;

  return (
    <footer className="flex h-6 shrink-0 items-center justify-between border-t border-border-subtle bg-surface px-2.5 text-[11px] text-ink-muted">
      <div className="flex min-w-0 items-center gap-3">
        <button
          type="button"
          onClick={() => dispatch({ type: "SET_LEFT_TAB", tab: "git" })}
          className="inline-flex items-center gap-1 rounded px-1 py-0.5 transition-colors hover:bg-surface-hover hover:text-ink"
          title="Open Git Changes"
        >
          <GitBranch className="h-3 w-3 text-accent" aria-hidden="true" />
          <span>{activeProject.branch}</span>
          {gitChanges.length > 0 && (
            <span className="rounded bg-accent/20 px-1 font-mono text-[10px] text-accent">
              {gitChanges.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => dispatch({ type: "SET_BOTTOM_TAB", tab: "problems" })}
          className="inline-flex items-center gap-2 rounded px-1 py-0.5 transition-colors hover:bg-surface-hover hover:text-ink"
          title="Open Problems Panel"
        >
          <span className="inline-flex items-center gap-1">
            <CircleX
              className={`h-3 w-3 ${errorCount > 0 ? "text-err" : "text-ink-muted"}`}
              aria-hidden="true"
            />
            {errorCount}
          </span>
          <span className="inline-flex items-center gap-1">
            <AlertTriangle
              className={`h-3 w-3 ${warnCount > 0 ? "text-warn" : "text-ink-muted"}`}
              aria-hidden="true"
            />
            {warnCount}
          </span>
        </button>

        <span className="hidden items-center gap-1 sm:inline-flex">
          <ShieldCheck className="h-3 w-3 text-ok" aria-hidden="true" />
          <span>{healthData?.offline_mode === false ? "Online" : "Offline"}</span>
        </span>

        <button
          type="button"
          onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true })}
          className="hidden items-center gap-1 rounded px-1 py-0.5 transition-colors hover:bg-surface-hover hover:text-ink md:inline-flex"
          title="Backend & SQLite diagnostics"
        >
          <Database className="h-3 w-3" aria-hidden="true" />
          <span>
            API {healthState} · SQLite {healthData?.database.status ?? "—"}
          </span>
        </button>
      </div>

      <div className="flex shrink-0 items-center gap-3 font-mono text-[10.5px]">
        <button
          type="button"
          onClick={() => dispatch({ type: "SET_RIGHT_TAB", tab: "chat" })}
          className="hidden rounded px-1 py-0.5 uppercase transition-colors hover:bg-surface-hover hover:text-ink sm:inline-flex"
          title="Current Agent Mode"
        >
          {state.agentMode}
        </button>
        {cursor && (
          <span>
            Ln {cursor.lineNumber}, Col {cursor.column}
          </span>
        )}
        {activeFile && (
          <>
            <span className="hidden md:inline">Spaces: {state.editorPrefs.tabSize}</span>
            <span className="hidden sm:inline uppercase">
              {activeFile.encoding ?? "UTF-8"}
            </span>
            <span className="hidden text-ink-secondary sm:inline">{activeFile.language}</span>
          </>
        )}
        <button
          type="button"
          onClick={() =>
            dispatch({
              type: "UPDATE_PREFS",
              patch: { wordWrap: state.editorPrefs.wordWrap === "on" ? "off" : "on" },
            })
          }
          className="hidden rounded px-1 py-0.5 transition-colors hover:bg-surface-hover hover:text-ink lg:inline-flex"
          title="Toggle Word Wrap"
        >
          Wrap: {state.editorPrefs.wordWrap}
        </button>
      </div>
    </footer>
  );
}
