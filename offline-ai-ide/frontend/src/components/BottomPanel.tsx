import { useState } from "react";
import {
  AlertTriangle,
  CircleX,
  FlaskConical,
  Info,
  ScrollText,
  Terminal,
  Trash2,
  X,
} from "lucide-react";
import { useIDE } from "../state/IDEContext";
import { TerminalPanel } from "../terminal/TerminalPanel";
import { TestResultsPanel } from "./TestResultsPanel";
import type { BottomPanelTab, LogLevel } from "../types/ide";

const TABS: Array<{ id: BottomPanelTab; label: string; icon: typeof Terminal }> = [
  { id: "terminal", label: "Terminal", icon: Terminal },
  { id: "logs", label: "Logs", icon: ScrollText },
  { id: "problems", label: "Problems", icon: AlertTriangle },
  { id: "tests", label: "Test Results", icon: FlaskConical },
];

export function BottomPanel() {
  const { state, dispatch } = useIDE();
  const [logFilter, setLogFilter] = useState<"all" | LogLevel>("all");

  const filteredLogs =
    logFilter === "all"
      ? state.logs
      : state.logs.filter((entry) => entry.level === logFilter);

  return (
    <section
      aria-label="Bottom panel"
      className="flex h-full min-h-0 flex-col border-t border-border-subtle bg-surface"
    >
      <div className="flex h-8 shrink-0 items-center justify-between border-b border-border-subtle px-2">
        <div role="tablist" aria-label="Bottom panel tabs" className="flex h-full items-center gap-0.5">
          {TABS.map(({ id, label, icon: Icon }) => {
            const isActive = state.bottomTab === id;
            const badgeCount =
              id === "problems"
                ? state.problems.length
                : id === "logs"
                  ? state.logs.length
                  : 0;

            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => dispatch({ type: "SET_BOTTOM_TAB", tab: id })}
                className={`relative flex h-full items-center gap-1.5 px-2.5 text-[11px] font-medium transition-colors ${
                  isActive
                    ? "text-ink before:absolute before:inset-x-1.5 before:bottom-0 before:h-[2px] before:rounded-full before:bg-accent"
                    : "text-ink-muted hover:text-ink-secondary"
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{label}</span>
                {badgeCount > 0 && (
                  <span
                    className={`rounded-full px-1.5 font-mono text-[10px] ${
                      id === "problems" &&
                      state.problems.some((p) => p.severity === "error")
                        ? "bg-err/15 text-err"
                        : "bg-surface-elevated text-ink-muted"
                    }`}
                  >
                    {badgeCount}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-1">
          {state.bottomTab === "logs" && (
            <>
              <select
                aria-label="Filter log level"
                value={logFilter}
                onChange={(event) => setLogFilter(event.target.value as "all" | LogLevel)}
                className="rounded border border-border-subtle bg-canvas px-1.5 py-0.5 text-[10px] text-ink-secondary focus:outline-none"
              >
                <option value="all">All Levels</option>
                <option value="info">Info</option>
                <option value="warn">Warnings</option>
                <option value="error">Errors</option>
              </select>
              <button
                type="button"
                title="Clear Logs"
                aria-label="Clear Logs"
                onClick={() => dispatch({ type: "CLEAR_LOGS" })}
                className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </>
          )}
          <button
            type="button"
            title="Close Bottom Panel (Ctrl+J)"
            aria-label="Close Bottom Panel"
            onClick={() => dispatch({ type: "UPDATE_LAYOUT", patch: { bottomOpen: false } })}
            className="rounded p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto bg-canvas">
        {state.bottomTab === "terminal" && <TerminalPanel />}

        {state.bottomTab === "logs" && (
          <div className="p-2 font-mono text-[11px]">
            {filteredLogs.length === 0 ? (
              <p className="p-3 text-ink-muted">No log entries matching the current filter.</p>
            ) : (
              filteredLogs.map((entry) => (
                <div
                  key={entry.id}
                  className="flex items-start gap-2.5 rounded px-2 py-1 hover:bg-surface/60"
                >
                  <span className="shrink-0 text-ink-muted">
                    {new Date(entry.timestamp).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                      second: "2-digit",
                    })}
                  </span>
                  <span
                    className={`w-11 shrink-0 uppercase ${
                      entry.level === "error"
                        ? "text-err"
                        : entry.level === "warn"
                          ? "text-warn"
                          : "text-accent"
                    }`}
                  >
                    {entry.level}
                  </span>
                  <span className="shrink-0 text-ink-muted">[{entry.source}]</span>
                  <span className="min-w-0 flex-1 break-words text-ink-secondary">
                    {entry.message}
                  </span>
                </div>
              ))
            )}
          </div>
        )}

        {state.bottomTab === "problems" && (
          <div className="p-2">
            {state.problems.length === 0 ? (
              <p className="p-3 text-xs text-ink-muted">
                No problems detected in open Monaco models. Live diagnostics update as you edit
                TypeScript, JavaScript, JSON, CSS, or HTML files.
              </p>
            ) : (
              <ul className="space-y-0.5">
                {state.problems.map((problem) => (
                  <li key={problem.id}>
                    <button
                      type="button"
                      onClick={() =>
                        dispatch({
                          type: "OPEN_FILE",
                          path: problem.path,
                          reveal: { line: problem.line, column: problem.column },
                        })
                      }
                      className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-xs transition-colors hover:bg-surface-hover"
                    >
                      {problem.severity === "error" ? (
                        <CircleX className="h-3.5 w-3.5 shrink-0 text-err" aria-hidden="true" />
                      ) : problem.severity === "warning" ? (
                        <AlertTriangle
                          className="h-3.5 w-3.5 shrink-0 text-warn"
                          aria-hidden="true"
                        />
                      ) : (
                        <Info className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                      )}
                      <span className="min-w-0 flex-1 truncate text-ink">{problem.message}</span>
                      <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                        {problem.path}:{problem.line}:{problem.column}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {state.bottomTab === "tests" && <TestResultsPanel />}
      </div>
    </section>
  );
}
