import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleX,
  ClipboardList,
  Eye,
  FileCode2,
  FlaskConical,
  Loader2,
  Pause,
  Play,
  ShieldAlert,
  Square,
  Terminal,
  Wrench,
} from "lucide-react";
import type { UseModelsResult } from "../hooks/useModels";
import {
  approveAgentPlan,
  cancelAgentRun,
  fetchAgentTools,
  pauseAgentRun,
  resolveAgentApproval,
  resumeAgentRun,
  streamAgentRun,
  type AgentToolDef,
  type AgentToolLogDTO,
  type OperatingMode,
  type PendingApprovalDTO,
  type TaskTelemetryDTO,
} from "../services/agent";
import { useIDE } from "../state/IDEContext";
import { DiffViewer } from "../components/DiffViewer";
import { MarkdownRenderer } from "./MarkdownRenderer";

interface AgentRunViewProps {
  modelsState: UseModelsResult;
}

const MODE_META: Record<OperatingMode, { label: string; desc: string }> = {
  ask: { label: "Ask", desc: "Read-only analysis & explanations (no edits or commands)" },
  plan: { label: "Plan", desc: "Inspect & draft implementation plan, wait for approval" },
  agent: { label: "Agent", desc: "Autonomous edits, commands, tests & self-correction" },
};

export function AgentRunView({ modelsState }: AgentRunViewProps) {
  const { state, activeProject, dispatch, refreshDiskTree } = useIDE();
  const [mode, setMode] = useState<OperatingMode>(() =>
    state.agentMode === "ask" || state.agentMode === "plan" ? state.agentMode : "agent",
  );
  const [task, setTask] = useState("");
  const [activeTaskLabel, setActiveTaskLabel] = useState<string | null>(null);
  const [maxIterations, setMaxIterations] = useState(12);
  const [autoApprove, setAutoApprove] = useState(false);
  const [tools, setTools] = useState<AgentToolDef[]>([]);

  const [runId, setRunId] = useState<string | null>(null);
  const [status, setStatus] = useState<string>("idle");
  const [iteration, setIteration] = useState(0);
  const [liveText, setLiveText] = useState("");
  const [finalMessage, setFinalMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [logs, setLogs] = useState<AgentToolLogDTO[]>([]);
  const [pending, setPending] = useState<PendingApprovalDTO | null>(null);
  const [telemetry, setTelemetry] = useState<TaskTelemetryDTO | null>(null);
  const [expandedLog, setExpandedLog] = useState<Record<string, boolean>>({});
  const [telemetryOpen, setTelemetryOpen] = useState(true);

  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    void fetchAgentTools()
      .then(setTools)
      .catch(() => setTools([]));
    return () => abortRef.current?.abort();
  }, []);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs.length, liveText, pending, finalMessage, telemetry?.plan?.summary]);

  const isActive =
    status === "running" ||
    status === "paused" ||
    status === "awaiting_approval" ||
    status === "awaiting_plan_approval";

  const upsertLog = (nextLog: AgentToolLogDTO) => {
    setLogs((prev) => {
      const idx = prev.findIndex((l) => l.call_id === nextLog.call_id);
      if (idx === -1) return [...prev, nextLog];
      const copy = [...prev];
      copy[idx] = nextLog;
      return copy;
    });
  };

  const handleModeChange = (nextMode: OperatingMode) => {
    setMode(nextMode);
    dispatch({ type: "SET_AGENT_MODE", mode: nextMode });
  };

  const handleStart = async () => {
    const clean = task.trim();
    if (!clean || isActive) return;

    setError(null);
    setLogs([]);
    setLiveText("");
    setFinalMessage("");
    setPending(null);
    setTelemetry(null);
    setIteration(0);
    setActiveTaskLabel(clean);
    setStatus("running");

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamAgentRun(
        {
          task: clean,
          mode,
          model: modelsState.defaultModel,
          max_iterations: maxIterations,
          auto_approve: mode === "agent" ? autoApprove : false,
        },
        (ev) => {
          if (ev.type === "run_started") {
            setRunId(ev.run_id);
            dispatch({
              type: "ADD_LOG",
              level: "info",
              source: ev.mode,
              message: `Started ${ev.mode.toUpperCase()} run ${ev.run_id} (${ev.model}).`,
            });
          } else if (ev.type === "iteration_start") {
            setIteration(ev.iteration);
            setMode(ev.mode);
            setLiveText("");
          } else if (ev.type === "agent_delta") {
            setLiveText((prev) => prev + ev.content);
          } else if (ev.type === "paused") {
            setStatus("paused");
          } else if (ev.type === "resumed") {
            setStatus("running");
          } else if (ev.type === "plan_ready") {
            setStatus("awaiting_plan_approval");
            setLiveText("");
          } else if (ev.type === "plan_approved") {
            setMode(ev.mode);
            setStatus("running");
          } else if (ev.type === "telemetry_update") {
            setTelemetry(ev.telemetry);
          } else if (ev.type === "agent_parse_error") {
            dispatch({
              type: "ADD_LOG",
              level: "warn",
              source: "agent",
              message: `Iter ${ev.iteration} parse error (recovering): ${ev.error}`,
            });
          } else if (ev.type === "checkpoint_created") {
            dispatch({
              type: "ADD_LOG",
              level: "info",
              source: "git",
              message: `Auto checkpoint created: ${ev.checkpoint.id} (${ev.checkpoint.kind}).`,
            });
          } else if (ev.type === "approval_required") {
            setPending(ev.approval);
            setStatus("awaiting_approval");
          } else if (ev.type === "tool_start") {
            setPending(null);
            setStatus("running");
            upsertLog({
              call_id: ev.call_id,
              iteration: ev.iteration,
              tool: ev.tool,
              arguments: ev.arguments,
              status: "running",
              output: "",
              error: null,
              duration_ms: 0,
              timestamp: new Date().toISOString(),
            });
          } else if (ev.type === "tool_result") {
            setPending(null);
            setStatus("running");
            upsertLog(ev.log);
            dispatch({
              type: "ADD_TOOL_RUN",
              entry: {
                tool: `${mode}.${ev.log.tool}`,
                target: JSON.stringify(ev.log.arguments).slice(0, 60),
                status: ev.log.status === "ok" ? "ok" : "error",
                durationMs: ev.log.duration_ms,
              },
            });
            if (ev.mutated_fs) void refreshDiskTree();
          } else if (ev.type === "error") {
            setError(ev.error);
            dispatch({ type: "ADD_LOG", level: "error", source: "agent", message: ev.error });
          } else if (ev.type === "run_complete") {
            setPending(null);
            setStatus(ev.status);
            setLiveText("");
            if (ev.final_message) setFinalMessage(ev.final_message);
            if (ev.error) setError(ev.error);
            dispatch({
              type: "ADD_ACTIVITY",
              item: {
                title: `${ev.mode.toUpperCase()} run ${ev.status}`,
                detail: clean.slice(0, 52),
                status: ev.status === "completed" ? "completed" : "waiting",
              },
            });
          }
        },
        controller.signal,
      );
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(err instanceof Error ? err.message : "Run failed.");
        setStatus("error");
      }
    } finally {
      abortRef.current = null;
    }
  };

  const handlePauseResume = async () => {
    if (!runId) return;
    if (status === "paused") {
      await resumeAgentRun(runId);
      setStatus("running");
    } else if (status === "running") {
      await pauseAgentRun(runId);
      setStatus("paused");
    }
  };

  const handleCancel = async () => {
    if (runId) await cancelAgentRun(runId);
    abortRef.current?.abort();
    setPending(null);
    setStatus("cancelled");
  };

  const handlePlanDecision = async (execute: boolean) => {
    if (!runId) return;
    try {
      await approveAgentPlan(runId, execute);
      setStatus(execute ? "running" : "cancelled");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit plan decision.");
    }
  };

  const handleDecision = async (decision: "approve" | "approve_run" | "deny") => {
    if (!runId || !pending) return;
    try {
      await resolveAgentApproval(runId, pending.approval_id, decision);
      setPending(null);
      setStatus("running");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit approval.");
    }
  };

  const plan = telemetry?.plan ?? null;
  const currentStep =
    plan && telemetry?.current_step_index !== null && telemetry?.current_step_index !== undefined
      ? plan.steps[telemetry.current_step_index] ?? null
      : null;

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Mode Switcher + Live Status Header */}
      <div className="shrink-0 space-y-2 border-b border-border-subtle px-3 py-2">
        <div className="flex items-center justify-between gap-2">
          <div className="grid flex-1 grid-cols-3 gap-0.5 rounded-md border border-border-subtle bg-canvas p-0.5 text-[11px]">
            {(["ask", "plan", "agent"] as OperatingMode[]).map((m) => (
              <button
                key={m}
                type="button"
                disabled={isActive}
                onClick={() => handleModeChange(m)}
                className={`rounded py-1 font-medium capitalize transition-colors disabled:opacity-60 ${
                  mode === m
                    ? m === "ask"
                      ? "bg-surface-elevated text-ok"
                      : m === "plan"
                        ? "bg-surface-elevated text-warn"
                        : "bg-accent-soft text-accent"
                    : "text-ink-muted hover:text-ink"
                }`}
              >
                {MODE_META[m].label}
              </button>
            ))}
          </div>

          <span
            className={`inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10px] ${
              status === "running"
                ? "bg-accent/15 text-accent"
                : status === "paused" || status === "awaiting_approval" || status === "awaiting_plan_approval"
                  ? "bg-warn/15 text-warn"
                  : status === "completed"
                    ? "bg-ok/15 text-ok"
                    : status === "error" || status === "max_iterations"
                      ? "bg-err/15 text-err"
                      : "bg-surface-elevated text-ink-muted"
            }`}
          >
            {status === "running" && <Loader2 className="h-2.5 w-2.5 animate-spin" aria-hidden="true" />}
            {isActive ? `#${iteration}/${maxIterations}` : status}
          </span>
        </div>
        <p className="text-[10px] text-ink-muted">{MODE_META[mode].desc}</p>
      </div>

      {/* Run Stream */}
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3 text-xs">
        {!modelsState.provider?.running && (
          <div className="flex items-start gap-2 rounded-lg border border-warn/35 bg-warn/10 px-3 py-2 text-[11px] text-ink">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warn" aria-hidden="true" />
            <div>
              <p className="font-medium text-warn">Local Ollama model not running</p>
              <button
                type="button"
                onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" })}
                className="mt-1 font-medium text-accent hover:underline"
              >
                Open Model Management →
              </button>
            </div>
          </div>
        )}

        {activeProject.source !== "backend-disk" && (
          <div className="rounded-lg border border-warn/35 bg-warn/10 px-3 py-2 text-[11px] text-ink-secondary">
            Open a real project folder from disk to run Ask, Plan, or Agent workflows.
          </div>
        )}

        {error && (
          <div role="alert" className="rounded-lg border border-err/40 bg-err/10 px-3 py-2 text-[11px] text-err">
            {error}
          </div>
        )}

        {/* Current Task Execution Telemetry */}
        {(activeTaskLabel || telemetry) && (
          <section className="overflow-hidden rounded-lg border border-border-subtle bg-canvas/70">
            <button
              type="button"
              onClick={() => setTelemetryOpen((v) => !v)}
              className="flex w-full items-center justify-between px-2.5 py-2 text-left text-[11px] font-semibold text-ink hover:bg-surface-hover"
            >
              <span className="flex items-center gap-1.5">
                {telemetryOpen ? (
                  <ChevronDown className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
                )}
                Task Execution
              </span>
              <span className="font-mono text-[10px] font-normal text-ink-muted">
                {telemetry?.files_inspected.length ?? 0} read ·{" "}
                {telemetry?.files_modified.length ?? 0} mod ·{" "}
                {telemetry?.commands_executed.length ?? 0} cmd
              </span>
            </button>

            {telemetryOpen && (
              <div className="space-y-2 border-t border-border-subtle p-2.5 text-[10.5px]">
                {activeTaskLabel && (
                  <div>
                    <div className="text-[9.5px] font-semibold tracking-wider text-ink-muted uppercase">
                      Current Task
                    </div>
                    <div className="mt-0.5 text-ink-secondary">{activeTaskLabel}</div>
                  </div>
                )}

                {currentStep && (
                  <div className="rounded border border-accent/30 bg-accent-soft/50 px-2 py-1">
                    <span className="font-semibold text-accent">Step {currentStep.id}:</span>{" "}
                    <span className="text-ink">{currentStep.title}</span>
                  </div>
                )}

                {telemetry && telemetry.files_inspected.length > 0 && (
                  <div>
                    <div className="flex items-center gap-1 text-[9.5px] font-semibold tracking-wider text-ink-muted uppercase">
                      <Eye className="h-3 w-3" aria-hidden="true" />
                      Files Inspected ({telemetry.files_inspected.length})
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {telemetry.files_inspected.map((f) => (
                        <span key={f} className="rounded bg-surface px-1.5 py-0.5 font-mono text-[9.5px] text-ink-secondary">
                          {f}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {telemetry && telemetry.files_modified.length > 0 && (
                  <div>
                    <div className="flex items-center gap-1 text-[9.5px] font-semibold tracking-wider text-ink-muted uppercase">
                      <FileCode2 className="h-3 w-3 text-warn" aria-hidden="true" />
                      Files Modified ({telemetry.files_modified.length})
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {telemetry.files_modified.map((f) => (
                        <span key={f} className="rounded border border-warn/30 bg-warn/10 px-1.5 py-0.5 font-mono text-[9.5px] text-warn">
                          {f}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {telemetry && telemetry.commands_executed.length > 0 && (
                  <div>
                    <div className="flex items-center gap-1 text-[9.5px] font-semibold tracking-wider text-ink-muted uppercase">
                      <Terminal className="h-3 w-3 text-accent" aria-hidden="true" />
                      Commands Executed ({telemetry.commands_executed.length})
                    </div>
                    <ul className="mt-1 space-y-0.5 font-mono text-[9.5px]">
                      {telemetry.commands_executed.map((c, idx) => (
                        <li key={idx} className="flex items-center justify-between gap-2 text-ink-secondary">
                          <span className="truncate">{c.command}</span>
                          <span className={c.ok ? "text-ok" : "text-err"}>
                            exit {c.exit_code ?? "?"}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {telemetry && telemetry.test_results.length > 0 && (
                  <div>
                    <div className="flex items-center gap-1 text-[9.5px] font-semibold tracking-wider text-ink-muted uppercase">
                      <FlaskConical className="h-3 w-3 text-ok" aria-hidden="true" />
                      Test Results ({telemetry.test_results.length})
                    </div>
                    <ul className="mt-1 space-y-0.5 font-mono text-[9.5px]">
                      {telemetry.test_results.map((t, idx) => (
                        <li key={idx} className="flex items-center justify-between gap-2">
                          <span className="truncate text-ink-secondary">
                            {t.framework} {t.target}
                          </span>
                          <span className={t.ok ? "text-ok" : "text-err"}>
                            {t.ok ? "PASS" : "FAIL"}
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {telemetry && telemetry.errors_encountered.length > 0 && (
                  <div>
                    <div className="flex items-center gap-1 text-[9.5px] font-semibold tracking-wider text-err uppercase">
                      <CircleX className="h-3 w-3" aria-hidden="true" />
                      Errors ({telemetry.errors_encountered.length})
                    </div>
                    <ul className="mt-1 space-y-0.5 font-mono text-[9.5px] text-err">
                      {telemetry.errors_encountered.slice(-5).map((errText, idx) => (
                        <li key={idx} className="break-words">{errText}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </section>
        )}

        {/* Execution Plan Card */}
        {plan && (
          <section className="rounded-lg border border-accent/35 bg-surface/80 p-3 text-xs">
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1.5 font-semibold text-ink">
                <ClipboardList className="h-4 w-4 text-accent" aria-hidden="true" />
                Execution Plan
              </span>
              <span className="rounded border border-accent/40 bg-accent-soft px-1.5 py-0.5 font-mono text-[9.5px] text-accent">
                {plan.scope_estimate}
              </span>
            </div>
            <p className="mt-1.5 text-[11px] leading-relaxed text-ink-secondary">{plan.summary}</p>

            {plan.affected_files.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1">
                {plan.affected_files.map((fp) => (
                  <span key={fp} className="rounded border border-border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[9.5px] text-ink-muted">
                    {fp}
                  </span>
                ))}
              </div>
            )}

            <ol className="mt-2.5 space-y-1.5">
              {plan.steps.map((step) => (
                <li
                  key={step.id}
                  className="flex items-start gap-2 rounded border border-border-subtle bg-canvas/60 px-2 py-1.5 text-[11px]"
                >
                  {step.status === "done" ? (
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ok" aria-hidden="true" />
                  ) : step.status === "in_progress" ? (
                    <Loader2 className="mt-0.5 h-3.5 w-3.5 shrink-0 animate-spin text-accent" aria-hidden="true" />
                  ) : (
                    <span className="mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border border-border-strong font-mono text-[9px] text-ink-muted">
                      {step.id}
                    </span>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-ink">{step.title}</div>
                    {step.detail && <div className="text-[10px] text-ink-muted">{step.detail}</div>}
                  </div>
                </li>
              ))}
            </ol>

            {status === "awaiting_plan_approval" && (
              <div className="mt-3 flex gap-2">
                <button
                  type="button"
                  onClick={() => void handlePlanDecision(true)}
                  className="rounded-md bg-ok px-2.5 py-1 text-[11px] font-medium text-canvas hover:brightness-110"
                >
                  Approve &amp; Execute Plan
                </button>
                <button
                  type="button"
                  onClick={() => void handlePlanDecision(false)}
                  className="rounded-md border border-err/50 bg-err/15 px-2.5 py-1 text-[11px] font-medium text-err hover:bg-err/25"
                >
                  Reject
                </button>
              </div>
            )}
          </section>
        )}

        {/* Destructive / Elevated Privilege Approval Card */}
        {pending && (
          <div
            className={`rounded-lg border p-3 text-xs ${
              pending.risk === "high"
                ? "border-err/60 bg-err/10"
                : "border-warn/50 bg-warn/10"
            }`}
          >
            <div className="flex items-center justify-between gap-2">
              <span
                className={`flex items-center gap-1.5 font-semibold ${
                  pending.risk === "high" ? "text-err" : "text-warn"
                }`}
              >
                <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                Approval Required: <code className="font-mono text-ink">{pending.tool}</code>
              </span>
              <span
                className={`rounded border px-1.5 py-0.5 font-mono text-[9.5px] uppercase ${
                  pending.risk === "high"
                    ? "border-err/50 bg-canvas text-err"
                    : "border-warn/40 bg-canvas text-warn"
                }`}
              >
                {pending.risk} risk
              </span>
            </div>
            {pending.risk_reason && (
              <p className="mt-1.5 rounded bg-canvas/70 px-2 py-1 text-[11px] font-medium text-err">
                {pending.risk_reason}
              </p>
            )}
            {pending.proposed_diff ? (
              <div className="mt-2">
                <div className="mb-1 text-[10px] font-semibold text-ink-muted uppercase">
                  Proposed Changes
                </div>
                <DiffViewer diff={pending.proposed_diff} maxHeightClass="max-h-44" />
              </div>
            ) : (
              <pre className="mt-2 max-h-36 overflow-auto rounded border border-border-subtle bg-canvas p-2 font-mono text-[10px] text-ink-secondary">
                {JSON.stringify(pending.arguments, null, 2)}
              </pre>
            )}
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => void handleDecision("approve")}
                className="rounded bg-ok px-2.5 py-1 text-[11px] font-medium text-canvas hover:brightness-110"
              >
                Approve
              </button>
              {!pending.always_confirm && (
                <button
                  type="button"
                  onClick={() => void handleDecision("approve_run")}
                  className="rounded border border-accent/50 bg-accent-soft px-2.5 py-1 text-[11px] font-medium text-accent hover:brightness-110"
                >
                  Approve All for Run
                </button>
              )}
              <button
                type="button"
                onClick={() => void handleDecision("deny")}
                className="rounded border border-err/50 bg-err/15 px-2.5 py-1 text-[11px] font-medium text-err hover:bg-err/25"
              >
                Deny
              </button>
            </div>
          </div>
        )}

        {/* Tool Execution Logs */}
        {logs.length > 0 && (
          <div className="space-y-1.5">
            <div className="flex items-center gap-1.5 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
              <Wrench className="h-3 w-3 text-accent" aria-hidden="true" />
              Tool Calls ({logs.length})
            </div>
            {logs.map((log) => {
              const isOpen = Boolean(expandedLog[log.call_id]);
              return (
                <div
                  key={log.call_id}
                  className="overflow-hidden rounded-md border border-border-subtle bg-canvas/70"
                >
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedLog((prev) => ({ ...prev, [log.call_id]: !prev[log.call_id] }))
                    }
                    className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left text-[11px] hover:bg-surface-hover"
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      {isOpen ? (
                        <ChevronDown className="h-3 w-3 shrink-0 text-ink-muted" aria-hidden="true" />
                      ) : (
                        <ChevronRight className="h-3 w-3 shrink-0 text-ink-muted" aria-hidden="true" />
                      )}
                      {log.status === "ok" ? (
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-ok" aria-hidden="true" />
                      ) : log.status === "running" ? (
                        <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-accent" aria-hidden="true" />
                      ) : (
                        <CircleX className="h-3.5 w-3.5 shrink-0 text-err" aria-hidden="true" />
                      )}
                      <span className="truncate font-mono font-medium text-ink">{log.tool}</span>
                    </span>
                    <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                      #{log.iteration} · {log.duration_ms}ms
                    </span>
                  </button>
                  {isOpen && (
                    <div className="space-y-1.5 border-t border-border-subtle bg-[#090b10] p-2 font-mono text-[10px]">
                      <pre className="whitespace-pre-wrap break-all text-ink-secondary">
                        {JSON.stringify(log.arguments, null, 2)}
                      </pre>
                      {log.output && (
                        <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-words text-ok/90">
                          {log.output}
                        </pre>
                      )}
                      {log.error && (
                        <pre className="whitespace-pre-wrap break-words text-err">{log.error}</pre>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Live streaming text */}
        {liveText && (
          <div className="rounded-lg border border-border-subtle bg-canvas/80 p-3">
            <div className="mb-1 flex items-center gap-1.5 font-mono text-[10px] text-accent">
              <Bot className="h-3 w-3" aria-hidden="true" />
              Iteration {iteration} ({mode})
            </div>
            <MarkdownRenderer content={liveText} />
          </div>
        )}

        {/* Final Summary */}
        {finalMessage && (
          <div className="rounded-lg border border-ok/30 bg-ok/5 p-3">
            <div className="mb-1 flex items-center gap-1.5 text-[10px] font-semibold text-ok uppercase">
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              Result
            </div>
            <MarkdownRenderer content={finalMessage} />
          </div>
        )}

        {logs.length === 0 && !liveText && !finalMessage && !plan && !error && (
          <div className="flex flex-wrap gap-1 pt-2">
            {tools
              .filter((t) => mode === "agent" || !t.requires_approval)
              .map((t) => (
                <span
                  key={t.name}
                  title={t.description}
                  className="rounded border border-border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[9.5px] text-ink-muted"
                >
                  {t.name}
                </span>
              ))}
          </div>
        )}

        <div ref={endRef} />
      </div>

      {/* Task Composer + Pause/Resume/Cancel */}
      <div className="shrink-0 border-t border-border-subtle bg-surface p-2.5">
        <div className="rounded-lg border border-border-strong bg-canvas p-2 focus-within:border-accent">
          <textarea
            rows={3}
            value={task}
            onChange={(e) => setTask(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void handleStart();
              }
            }}
            placeholder={
              mode === "ask"
                ? "Ask a read-only question about the project…"
                : mode === "plan"
                  ? "Describe a change to analyse and plan before editing…"
                  : "Describe a task to implement, test, and fix autonomously…"
            }
            aria-label="Task prompt"
            className="w-full resize-none bg-transparent text-xs leading-relaxed text-ink placeholder:text-ink-muted focus:outline-none"
          />

          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle pt-2 text-[10px]">
            <div className="flex items-center gap-2 text-ink-muted">
              <label className="flex items-center gap-1" title="Maximum iterations">
                <span>Max</span>
                <select
                  value={maxIterations}
                  onChange={(e) => setMaxIterations(Number(e.target.value))}
                  className="rounded border border-border-subtle bg-surface px-1 py-0.5 text-[10px] text-ink"
                >
                  {[4, 8, 12, 20].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
              {mode === "agent" && (
                <label
                  className="flex items-center gap-1"
                  title="Auto-approve non-destructive ops (deletes and elevated commands ALWAYS prompt)"
                >
                  <input
                    type="checkbox"
                    checked={autoApprove}
                    onChange={(e) => setAutoApprove(e.target.checked)}
                  />
                  <span>Auto</span>
                </label>
              )}
            </div>

            <div className="flex items-center gap-1.5">
              {isActive ? (
                <>
                  {(status === "running" || status === "paused") && (
                    <button
                      type="button"
                      onClick={() => void handlePauseResume()}
                      className="inline-flex h-6 items-center gap-1 rounded-md border border-warn/50 bg-warn/15 px-2 text-[11px] font-medium text-warn hover:bg-warn/25"
                    >
                      {status === "paused" ? (
                        <>
                          <Play className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                          Resume
                        </>
                      ) : (
                        <>
                          <Pause className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                          Pause
                        </>
                      )}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => void handleCancel()}
                    className="inline-flex h-6 items-center gap-1 rounded-md border border-err/50 bg-err/15 px-2 text-[11px] font-medium text-err hover:bg-err/25"
                  >
                    <Square className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                    Cancel
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  disabled={!task.trim()}
                  onClick={() => void handleStart()}
                  className="inline-flex h-6 items-center gap-1 rounded-md bg-accent px-2.5 text-[11px] font-medium text-canvas hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
                >
                  <Play className="h-3 w-3 fill-current" aria-hidden="true" />
                  Run {MODE_META[mode].label}
                </button>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
