import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleX,
  FileCode2,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  analyzeTestFailure,
  clearTestRuns,
  detectTestFrameworks,
  fetchTestRuns,
  runTests,
  type DetectedFrameworkDTO,
  type FailureAnalysisDTO,
  type TestRunRecordDTO,
  type TestRunStatus,
} from "../services/testing";
import { useIDE } from "../state/IDEContext";

function statusMeta(status: TestRunStatus) {
  switch (status) {
    case "passed":
      return {
        label: "PASSED",
        badgeClass: "bg-ok/15 text-ok border-ok/30",
        icon: CheckCircle2,
      };
    case "failed":
      return {
        label: "FAILED",
        badgeClass: "bg-err/15 text-err border-err/30",
        icon: CircleX,
      };
    case "error":
      return {
        label: "ERROR",
        badgeClass: "bg-err/15 text-err border-err/30",
        icon: CircleX,
      };
    case "unavailable":
    default:
      return {
        label: "UNAVAILABLE",
        badgeClass: "bg-warn/15 text-warn border-warn/30",
        icon: AlertTriangle,
      };
  }
}

export function TestResultsPanel() {
  const { state, dispatch } = useIDE();
  const [frameworks, setFrameworks] = useState<DetectedFrameworkDTO[]>([]);
  const [selectedKey, setSelectedKey] = useState<string>("auto");
  const [target, setTarget] = useState<string>("");
  const [runs, setRuns] = useState<TestRunRecordDTO[]>([]);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<FailureAnalysisDTO | null>(null);
  const [loadingDetect, setLoadingDetect] = useState(false);
  const [running, setRunning] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [showRawOutput, setShowRawOutput] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeRun = runs.find((r) => r.run_id === activeRunId) ?? runs[0] ?? null;

  const refresh = useCallback(async () => {
    setLoadingDetect(true);
    setError(null);
    try {
      const [det, history] = await Promise.all([detectTestFrameworks(), fetchTestRuns(20)]);
      setFrameworks(det.frameworks);
      setRuns(history);
      if (history.length > 0 && !activeRunId) {
        setActiveRunId(history[0].run_id);
      }
      if (selectedKey === "auto") {
        const def = det.frameworks.find((f) => f.is_default && f.available);
        if (def) {
          setSelectedKey(`${def.id}::${def.cwd}`);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to detect test frameworks.");
    } finally {
      setLoadingDetect(false);
    }
  }, [activeRunId, selectedKey]);

  useEffect(() => {
    void refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.activeProjectId]);

  const handleRun = async (previousRunId?: string | null) => {
    setRunning(true);
    setError(null);
    setAnalysis(null);
    try {
      let framework = "auto";
      let cwd = "";
      if (selectedKey !== "auto") {
        const sep = selectedKey.indexOf("::");
        if (sep >= 0) {
          framework = selectedKey.slice(0, sep);
          cwd = selectedKey.slice(sep + 2);
        } else {
          framework = selectedKey;
        }
      }
      const record = await runTests({
        framework,
        cwd,
        target: target.trim(),
        previous_run_id: previousRunId ?? null,
      });
      setRuns((prev) => [record, ...prev.filter((r) => r.run_id !== record.run_id)].slice(0, 20));
      setActiveRunId(record.run_id);
      setShowRawOutput(record.status !== "passed");
      dispatch({
        type: "ADD_LOG",
        level: record.ok ? "info" : record.status === "unavailable" ? "warn" : "error",
        source: "testing",
        message: record.summary,
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Test execution failed.";
      setError(msg);
      dispatch({ type: "ADD_LOG", level: "error", source: "testing", message: msg });
    } finally {
      setRunning(false);
    }
  };

  const handleAnalyze = async () => {
    if (!activeRun) return;
    setAnalyzing(true);
    setError(null);
    try {
      const res = await analyzeTestFailure(activeRun.run_id);
      setAnalysis(res);
      if (res.error) {
        setError(res.error);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failure analysis failed.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleClear = async () => {
    try {
      await clearTestRuns();
      setRuns([]);
      setActiveRunId(null);
      setAnalysis(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear test history.");
    }
  };

  const openFileAt = (path: string, line?: number | null, column?: number | null) => {
    dispatch({
      type: "OPEN_FILE",
      path,
      reveal: line ? { line, column: column ?? 1 } : undefined,
    });
  };

  const selectedFramework = frameworks.find((f) => `${f.id}::${f.cwd}` === selectedKey) ?? null;

  return (
    <div className="flex h-full min-h-0 flex-col bg-canvas text-[11px]">
      {/* Controls bar */}
      <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-border-subtle bg-surface/60 px-2.5 py-1.5">
        <select
          aria-label="Test framework"
          value={selectedKey}
          onChange={(e) => setSelectedKey(e.target.value)}
          className="max-w-[260px] rounded border border-border-subtle bg-canvas px-2 py-1 text-[11px] text-ink focus:border-accent focus:outline-none"
        >
          <option value="auto">Auto-detect framework</option>
          {frameworks.map((fw) => {
            const key = `${fw.id}::${fw.cwd}`;
            return (
              <option key={key} value={key}>
                {fw.available ? "● " : "○ "}
                {fw.label}
                {!fw.available ? " (unavailable)" : ""}
              </option>
            );
          })}
        </select>

        <input
          type="text"
          value={target}
          onChange={(e) => setTarget(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !running) void handleRun(null);
          }}
          placeholder="Optional target path (e.g. backend/tests/test_health.py)"
          className="min-w-[180px] flex-1 rounded border border-border-subtle bg-canvas px-2 py-1 font-mono text-[11px] text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
        />

        <button
          type="button"
          disabled={running}
          onClick={() => void handleRun(null)}
          className="flex items-center gap-1 rounded bg-accent px-2.5 py-1 font-medium text-white transition-colors hover:bg-accent/90 disabled:opacity-50"
        >
          {running ? (
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
          ) : (
            <Play className="h-3 w-3" aria-hidden="true" />
          )}
          <span>{running ? "Running..." : "Run Tests"}</span>
        </button>

        <button
          type="button"
          title="Re-detect frameworks"
          aria-label="Re-detect frameworks"
          disabled={loadingDetect}
          onClick={() => void refresh()}
          className="rounded border border-border-subtle p-1 text-ink-muted hover:bg-surface-hover hover:text-ink disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loadingDetect ? "animate-spin" : ""}`} aria-hidden="true" />
        </button>

        {runs.length > 0 && (
          <button
            type="button"
            title="Clear test history"
            aria-label="Clear test history"
            onClick={() => void handleClear()}
            className="rounded border border-border-subtle p-1 text-ink-muted hover:bg-surface-hover hover:text-ink"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}
      </div>

      {/* Selected framework note */}
      {selectedFramework && (selectedFramework.unavailable_reason || selectedFramework.notes) && (
        <div className="flex shrink-0 items-center justify-between gap-2 border-b border-border-subtle bg-surface/30 px-2.5 py-1 text-[10px] text-ink-muted">
          <span className="truncate">
            <code className="font-mono text-ink-secondary">{selectedFramework.command}</code>
            {selectedFramework.unavailable_reason ? (
              <span className="ml-2 text-warn">{selectedFramework.unavailable_reason}</span>
            ) : (
              <span className="ml-2">{selectedFramework.notes}</span>
            )}
          </span>
        </div>
      )}

      {/* Error banner */}
      {error && (
        <div className="flex shrink-0 items-center gap-2 border-b border-err/30 bg-err/10 px-2.5 py-1.5 text-[11px] text-err">
          <CircleX className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1 break-words">{error}</span>
        </div>
      )}

      {/* Main body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-2.5">
        {!activeRun ? (
          <div className="flex h-full flex-col justify-center gap-2 px-2 text-ink-muted">
            <p className="text-ink-secondary">
              {frameworks.length > 0
                ? `Detected ${frameworks.length} testing check(s) in the active workspace: ${frameworks.map((f) => f.label).join(", ")}.`
                : "No testing frameworks detected yet in the active workspace."}
            </p>
            <p className="text-[10px]">
              Supports Python/pytest, unittest, JavaScript/npm, TypeScript (tsc), PHP (php -l / PHPUnit),
              and MySQL-compatible SQL checks. Click <strong className="text-ink">Run Tests</strong> to execute real checks.
            </p>
          </div>
        ) : (
          <div className="space-y-2.5">
            {/* Result summary header */}
            {(() => {
              const meta = statusMeta(activeRun.status);
              const StatusIcon = meta.icon;
              return (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-border-subtle bg-surface/60 px-2.5 py-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <span
                      className={`inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${meta.badgeClass}`}
                    >
                      <StatusIcon className="h-3 w-3" aria-hidden="true" />
                      {meta.label}
                    </span>
                    {activeRun.resolved === true && (
                      <span className="rounded border border-ok/30 bg-ok/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-ok">
                        RESOLVED
                      </span>
                    )}
                    {activeRun.resolved === false && (
                      <span className="rounded border border-err/30 bg-err/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-err">
                        STILL FAILING
                      </span>
                    )}
                    <span className="truncate font-medium text-ink">{activeRun.summary}</span>
                  </div>

                  <div className="flex shrink-0 items-center gap-2 text-[10px] text-ink-muted">
                    <span className="font-mono text-ok">{activeRun.passed_count} passed</span>
                    <span className="font-mono text-err">{activeRun.failed_count} failed</span>
                    {activeRun.skipped_count > 0 && (
                      <span className="font-mono">{activeRun.skipped_count} skipped</span>
                    )}
                    <span className="font-mono">
                      exit={activeRun.exit_code === null ? "n/a" : activeRun.exit_code}
                    </span>
                    <span className="font-mono">{activeRun.duration_ms}ms</span>

                    {activeRun.status !== "passed" && (
                      <>
                        <button
                          type="button"
                          disabled={analyzing}
                          onClick={() => void handleAnalyze()}
                          className="flex items-center gap-1 rounded border border-accent/40 bg-accent/10 px-2 py-0.5 text-[10px] font-medium text-accent hover:bg-accent/20 disabled:opacity-50"
                        >
                          {analyzing ? (
                            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                          ) : (
                            <Sparkles className="h-3 w-3" aria-hidden="true" />
                          )}
                          <span>Analyse Failure</span>
                        </button>
                        <button
                          type="button"
                          disabled={running}
                          onClick={() => void handleRun(activeRun.run_id)}
                          className="flex items-center gap-1 rounded border border-border-subtle bg-canvas px-2 py-0.5 text-[10px] font-medium text-ink hover:bg-surface-hover disabled:opacity-50"
                        >
                          <RotateCcw className="h-3 w-3" aria-hidden="true" />
                          <span>Re-run</span>
                        </button>
                      </>
                    )}
                  </div>
                </div>
              );
            })()}

            {/* Command info */}
            <div className="flex flex-wrap items-center gap-2 px-1 text-[10px] text-ink-muted">
              <span>
                Command: <code className="font-mono text-ink-secondary">{activeRun.command}</code>
              </span>
              {activeRun.cwd && (
                <span>
                  CWD: <code className="font-mono text-ink-secondary">{activeRun.cwd}</code>
                </span>
              )}
              <span className="font-mono">
                {new Date(activeRun.timestamp).toLocaleTimeString([], {
                  hour: "2-digit",
                  minute: "2-digit",
                  second: "2-digit",
                })}
              </span>
            </div>

            {/* Located source files */}
            {activeRun.located_files.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 px-1">
                <span className="text-[10px] font-medium text-ink-muted">Located files:</span>
                {activeRun.located_files.map((fp) => (
                  <button
                    key={fp}
                    type="button"
                    onClick={() => openFileAt(fp)}
                    className="inline-flex items-center gap-1 rounded border border-border-subtle bg-surface px-1.5 py-0.5 font-mono text-[10px] text-ink-secondary hover:border-accent/50 hover:text-ink"
                  >
                    <FileCode2 className="h-3 w-3 text-accent" aria-hidden="true" />
                    {fp}
                  </button>
                ))}
              </div>
            )}

            {/* Parsed failures */}
            {activeRun.failures.length > 0 && (
              <div className="space-y-1">
                <div className="px-1 text-[10px] font-semibold uppercase tracking-wide text-ink-muted">
                  Failures ({activeRun.failures.length})
                </div>
                {activeRun.failures.map((f, idx) => (
                  <div
                    key={`${f.test_name}-${idx}`}
                    className="rounded border border-err/25 bg-err/5 px-2.5 py-1.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <span className="mr-1.5 rounded bg-err/15 px-1 py-0.5 font-mono text-[9px] text-err">
                          {f.error_type}
                        </span>
                        <span className="font-medium text-ink">{f.test_name}</span>
                      </div>
                      {f.file && (
                        <button
                          type="button"
                          onClick={() => openFileAt(f.file!, f.line, f.column)}
                          className="shrink-0 font-mono text-[10px] text-accent hover:underline"
                        >
                          {f.file}
                          {f.line ? `:${f.line}` : ""}
                          {f.column ? `:${f.column}` : ""}
                        </button>
                      )}
                    </div>
                    <p className="mt-1 break-words font-mono text-[10px] text-ink-secondary">
                      {f.message}
                    </p>
                    {f.snippet && (
                      <pre className="mt-1 overflow-x-auto rounded bg-canvas/80 px-2 py-1 font-mono text-[10px] text-ink-muted">
                        {f.snippet}
                      </pre>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* AI Failure Analysis */}
            {analysis && !analysis.error && (
              <div className="space-y-1.5 rounded border border-accent/30 bg-accent/5 px-2.5 py-2">
                <div className="flex items-center gap-1.5 font-semibold text-accent">
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>AI Failure Diagnosis</span>
                  {analysis.model && (
                    <span className="font-mono text-[10px] font-normal text-ink-muted">
                      ({analysis.model})
                    </span>
                  )}
                </div>
                <p className="text-ink">{analysis.summary}</p>
                {analysis.root_cause && (
                  <p className="text-[10px] text-ink-secondary">
                    <strong className="text-ink">Root cause:</strong> {analysis.root_cause}
                  </p>
                )}
                {analysis.suggested_fixes.length > 0 && (
                  <div className="space-y-1 pt-1">
                    {analysis.suggested_fixes.map((fix, i) => (
                      <div key={i} className="rounded border border-border-subtle bg-canvas/80 p-2">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[10px] text-accent">{fix.file}</span>
                          {fix.file && (
                            <button
                              type="button"
                              onClick={() => openFileAt(fix.file!)}
                              className="text-[10px] text-ink-muted hover:text-ink"
                            >
                              Open
                            </button>
                          )}
                        </div>
                        {fix.explanation && (
                          <p className="mt-0.5 text-[10px] text-ink-secondary">{fix.explanation}</p>
                        )}
                        {fix.replacement && (
                          <pre className="mt-1 overflow-x-auto rounded bg-surface p-1.5 font-mono text-[10px] text-ok">
                            {fix.replacement}
                          </pre>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Raw output toggle */}
            {(activeRun.stdout || activeRun.stderr) && (
              <div className="rounded border border-border-subtle bg-surface/40">
                <button
                  type="button"
                  onClick={() => setShowRawOutput((v) => !v)}
                  className="flex w-full items-center gap-1.5 px-2 py-1 text-left text-[10px] font-medium text-ink-secondary hover:text-ink"
                >
                  {showRawOutput ? (
                    <ChevronDown className="h-3 w-3" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-3 w-3" aria-hidden="true" />
                  )}
                  <span>Raw Test Output (stdout / stderr)</span>
                </button>
                {showRawOutput && (
                  <pre className="max-h-60 overflow-auto border-t border-border-subtle bg-canvas p-2 font-mono text-[10px] leading-relaxed text-ink-secondary">
                    {activeRun.stdout}
                    {activeRun.stderr ? `\n[stderr]\n${activeRun.stderr}` : ""}
                  </pre>
                )}
              </div>
            )}

            {/* Recent runs history */}
            {runs.length > 1 && (
              <div className="flex flex-wrap items-center gap-1 border-t border-border-subtle pt-2">
                <span className="mr-1 text-[10px] text-ink-muted">Recent:</span>
                {runs.slice(0, 8).map((r) => {
                  const isSel = r.run_id === activeRun.run_id;
                  const dot =
                    r.status === "passed"
                      ? "bg-ok"
                      : r.status === "unavailable"
                        ? "bg-warn"
                        : "bg-err";
                  return (
                    <button
                      key={r.run_id}
                      type="button"
                      onClick={() => {
                        setActiveRunId(r.run_id);
                        setAnalysis(null);
                      }}
                      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] transition-colors ${
                        isSel
                          ? "border-accent/60 bg-accent/10 text-ink"
                          : "border-border-subtle bg-surface text-ink-muted hover:text-ink"
                      }`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${dot}`} />
                      {r.framework}
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
