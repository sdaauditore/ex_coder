import { Activity, Bot, CheckCircle2, Clock, Wrench } from "lucide-react";
import type { HealthState } from "../hooks/useBackendHealth";
import type { UseModelsResult } from "../hooks/useModels";
import type { BackendHealth } from "../services/health";
import { useIDE } from "../state/IDEContext";

interface ActivityViewProps {
  healthState: HealthState;
  healthData: BackendHealth | null;
  modelsState: UseModelsResult;
}

export function ActivityView({ healthState, healthData, modelsState }: ActivityViewProps) {
  const { state, dispatch } = useIDE();
  const genStatus = modelsState.generation?.status ?? "idle";

  return (
    <div className="flex h-full min-h-0 flex-col space-y-4 overflow-y-auto p-3">
      {/* Model & Generation Status */}
      <section className="rounded-lg border border-border-subtle bg-canvas/60 p-3">
        <div className="flex items-center justify-between">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold text-ink">
            <Bot className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            Model &amp; Runtime Status
          </h3>
          <span
            className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
              modelsState.provider?.running
                ? "border-ok/35 bg-ok/10 text-ok"
                : "border-warn/35 bg-warn/10 text-warn"
            }`}
          >
            {modelsState.provider?.running ? "Ollama Online" : "Ollama Offline"}
          </span>
        </div>

        <dl className="mt-2.5 grid grid-cols-2 gap-2 text-[11px]">
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Backend API</dt>
            <dd className="mt-0.5 font-mono font-medium text-ink">{healthState}</dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Generation</dt>
            <dd className="mt-0.5 font-mono font-medium text-accent capitalize">{genStatus}</dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Default Model</dt>
            <dd className="mt-0.5 truncate font-mono text-ink-secondary">
              {modelsState.defaultModel ?? "none"}
            </dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Loaded / SQLite</dt>
            <dd className="mt-0.5 font-mono text-ink-secondary">
              {modelsState.runningModels.length} / {healthData?.database.status ?? "—"}
            </dd>
          </div>
        </dl>

        <button
          type="button"
          onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" })}
          className="mt-2.5 w-full rounded border border-border-subtle bg-surface-elevated px-2.5 py-1 text-[11px] font-medium text-ink hover:border-accent/60"
        >
          Manage Local Models
        </button>
      </section>

      {/* Task Activity */}
      <section>
        <h3 className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
          <Activity className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
          Task Activity ({state.activities.length})
        </h3>
        {state.activities.length === 0 ? (
          <p className="text-xs text-ink-muted">No workspace activity yet.</p>
        ) : (
          <ul className="space-y-1.5">
            {state.activities.slice(0, 20).map((item) => (
              <li
                key={item.id}
                className="flex items-start gap-2 rounded-md border border-border-subtle bg-canvas/50 px-2.5 py-2 text-xs"
              >
                {item.status === "waiting" ? (
                  <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />
                ) : (
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ok" aria-hidden="true" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="truncate font-medium text-ink">{item.title}</div>
                  <div className="truncate text-[11px] text-ink-muted">{item.detail}</div>
                </div>
                <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                  {new Date(item.timestamp).toLocaleTimeString([], {
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Tool Execution History */}
      <section>
        <h3 className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
          <Wrench className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
          Tool Execution History ({state.toolHistory.length})
        </h3>
        {state.toolHistory.length === 0 ? (
          <div className="rounded-md border border-border-subtle bg-canvas/50 p-3 text-[11px] text-ink-muted">
            No tool executions recorded yet. File saves, project actions, git commits, and Ollama
            chat requests appear here in real time.
          </div>
        ) : (
          <ul className="space-y-1">
            {state.toolHistory.slice(0, 25).map((entry) => (
              <li
                key={entry.id}
                className="flex items-center justify-between gap-2 rounded border border-border-subtle bg-canvas/40 px-2.5 py-1.5 text-[11px]"
              >
                <div className="min-w-0 flex-1">
                  <span className="font-mono font-medium text-ink">{entry.tool}</span>
                  <span className="ml-1.5 truncate text-ink-muted">{entry.target}</span>
                </div>
                <span
                  className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[10px] ${
                    entry.status === "ok"
                      ? "bg-ok/10 text-ok"
                      : entry.status === "unavailable"
                        ? "bg-warn/10 text-warn"
                        : "bg-err/10 text-err"
                  }`}
                >
                  {entry.status}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
