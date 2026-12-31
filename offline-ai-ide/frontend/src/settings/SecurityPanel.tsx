import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Database,
  Lock,
  RefreshCw,
  RotateCcw,
  Shield,
  Trash2,
} from "lucide-react";
import {
  clearAuditLogs,
  fetchAuditLogs,
  fetchBackups,
  fetchIntegrityReport,
  fetchSecurityPolicy,
  restoreBackup,
  updateSecurityPolicy,
  type ApprovalPolicyMode,
  type AuditEventDTO,
  type BackupEntryDTO,
  type IntegrityReportDTO,
  type SecurityPolicyDTO,
} from "../services/security";
import { useIDE } from "../state/IDEContext";

export function SecurityPanel() {
  const { dispatch } = useIDE();
  const [policy, setPolicy] = useState<SecurityPolicyDTO | null>(null);
  const [backups, setBackups] = useState<BackupEntryDTO[]>([]);
  const [events, setEvents] = useState<AuditEventDTO[]>([]);
  const [integrity, setIntegrity] = useState<IntegrityReportDTO | null>(null);
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pol, bak, aud] = await Promise.all([
        fetchSecurityPolicy(),
        fetchBackups(30),
        fetchAuditLogs(severityFilter, 80),
      ]);
      setPolicy(pol);
      setBackups(bak);
      setEvents(aud);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load security data.");
    } finally {
      setLoading(false);
    }
  }, [severityFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const applyPolicy = async (patch: Partial<SecurityPolicyDTO>) => {
    setError(null);
    setNotice(null);
    try {
      const updated = await updateSecurityPolicy(patch);
      setPolicy(updated);
      setNotice("Security policy saved.");
      dispatch({ type: "ADD_LOG", level: "info", source: "security", message: "Security policy updated." });
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update policy.");
    }
  };

  const runIntegrity = async () => {
    setError(null);
    setNotice(null);
    try {
      const report = await fetchIntegrityReport();
      setIntegrity(report);
      setNotice(`SQLite integrity check: ${report.database.status.toUpperCase()}`);
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Integrity check failed.");
    }
  };

  const handleRestore = async (bak: BackupEntryDTO) => {
    if (!window.confirm(`Restore backup of '${bak.path}' from ${new Date(bak.created_at).toLocaleString()}?`)) {
      return;
    }
    setError(null);
    try {
      const res = await restoreBackup(bak.id);
      setNotice(`Restored '${res.path}' from backup ${res.restored}.`);
      dispatch({ type: "ADD_LOG", level: "warn", source: "security", message: `Restored backup for ${res.path}` });
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Backup restore failed.");
    }
  };

  const handleClearAudit = async () => {
    if (!window.confirm("Clear all stored security audit log entries?")) return;
    try {
      await clearAuditLogs();
      void loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear audit log.");
    }
  };

  return (
    <div className="space-y-5 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Shield className="h-4 w-4 text-accent" aria-hidden="true" />
          <span className="font-semibold text-ink">Security Policy, Backups & Integrity</span>
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1 rounded border border-border-subtle bg-surface-elevated px-2.5 py-1 text-[11px] text-ink hover:border-accent/60 disabled:opacity-50"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} aria-hidden="true" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="rounded border border-err/40 bg-err/10 px-3 py-2 text-[11px] text-err">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-ok/40 bg-ok/10 px-3 py-2 text-[11px] text-ok">
          {notice}
        </div>
      )}

      {policy && (
        <div className="space-y-3 rounded-lg border border-border-subtle bg-canvas/60 p-3.5">
          <div className="flex items-center gap-1.5 rounded border border-ok/30 bg-ok/5 px-2.5 py-1.5 text-[11px] text-ok">
            <Lock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              Destructive & system-level commands always require explicit confirmation (locked ON).
            </span>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="text-[11px] text-ink-muted">Approval Policy</span>
              <select
                value={policy.approval_policy}
                onChange={(e) => void applyPolicy({ approval_policy: e.target.value as ApprovalPolicyMode })}
                className="w-full rounded border border-border-subtle bg-surface px-2 py-1.5 text-xs text-ink focus:border-accent focus:outline-none"
              >
                <option value="strict">Strict (confirm every write & command)</option>
                <option value="standard">Standard (confirm unless approved for run)</option>
                <option value="workspace_only">Workspace Only (auto-edit safe files, confirm commands/deletes)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] text-ink-muted">Max Command Timeout (seconds)</span>
              <input
                type="number"
                min={5}
                max={600}
                value={policy.max_command_timeout_seconds}
                onChange={(e) =>
                  void applyPolicy({
                    max_command_timeout_seconds: Math.max(5, Math.min(600, Number(e.target.value) || 120)),
                  })
                }
                className="w-full rounded border border-border-subtle bg-surface px-2 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="text-[11px] text-ink-muted">Max Editable File Size (MB)</span>
              <input
                type="number"
                min={1}
                max={20}
                value={policy.max_file_size_mb}
                onChange={(e) =>
                  void applyPolicy({ max_file_size_mb: Math.max(1, Math.min(20, Number(e.target.value) || 2)) })
                }
                className="w-full rounded border border-border-subtle bg-surface px-2 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none"
              />
            </label>

            <label className="space-y-1">
              <span className="text-[11px] text-ink-muted">Max Concurrent Agent Runs</span>
              <select
                value={policy.max_concurrent_agent_runs}
                onChange={(e) => void applyPolicy({ max_concurrent_agent_runs: Number(e.target.value) })}
                className="w-full rounded border border-border-subtle bg-surface px-2 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none"
              >
                <option value={1}>1 (recommended, prevents race conditions)</option>
                <option value={2}>2</option>
              </select>
            </label>
          </div>

          <div className="flex flex-wrap gap-2 pt-1">
            {(
              [
                ["auto_backup_enabled", "Auto Backups"],
                ["allow_shell_execution", "Shell Execution"],
                ["allow_python_execution", "Python Execution"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-pressed={policy[key]}
                onClick={() => void applyPolicy({ [key]: !policy[key] })}
                className={`rounded border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  policy[key]
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-border-subtle bg-surface text-ink-muted"
                }`}
              >
                {label}: {policy[key] ? "ON" : "OFF"}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Database Integrity */}
      <div className="space-y-2 rounded-lg border border-border-subtle bg-canvas/60 p-3.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 font-medium text-ink">
            <Database className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            <span>Database Integrity & Sessions</span>
          </div>
          <button
            type="button"
            onClick={() => void runIntegrity()}
            className="rounded border border-border-subtle bg-surface-elevated px-2.5 py-1 text-[11px] text-ink hover:border-accent/60"
          >
            Run Integrity Check
          </button>
        </div>
        {integrity && (
          <div className="flex flex-wrap items-center gap-3 font-mono text-[10px] text-ink-secondary">
            <span className={`inline-flex items-center gap-1 ${integrity.database.ok ? "text-ok" : "text-err"}`}>
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              {integrity.database.status}
            </span>
            <span>journal={integrity.database.journal_mode}</span>
            <span>fk={String(integrity.database.foreign_keys)}</span>
            <span>size={((integrity.database.size_bytes ?? 0) / 1024).toFixed(1)} KB</span>
            <span>terminals={integrity.terminal_sessions_active}</span>
            <span>runs={integrity.agent_runs_tracked}</span>
          </div>
        )}
      </div>

      {/* Automatic Backups */}
      <div className="space-y-2">
        <div className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
          Automatic Backups ({backups.length})
        </div>
        {backups.length === 0 ? (
          <p className="rounded border border-border-subtle bg-canvas/40 p-3 text-[11px] text-ink-muted">
            No automatic backups yet. Backups are created automatically outside the workspace before overwriting or deleting files.
          </p>
        ) : (
          <div className="max-h-40 divide-y divide-border-subtle overflow-y-auto rounded border border-border-subtle bg-canvas/60">
            {backups.map((b) => (
              <div key={b.id} className="flex items-center justify-between gap-2 px-3 py-1.5 text-[11px]">
                <div className="min-w-0 flex-1">
                  <div className="truncate font-mono text-ink">{b.path}</div>
                  <div className="text-[10px] text-ink-muted">
                    {b.reason} · {b.type} · {b.size_bytes} B · {new Date(b.created_at).toLocaleTimeString()}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void handleRestore(b)}
                  className="inline-flex shrink-0 items-center gap-1 rounded border border-border-subtle bg-surface px-2 py-0.5 text-[10px] text-ink hover:border-accent/60"
                >
                  <RotateCcw className="h-3 w-3" aria-hidden="true" />
                  Restore
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Audit Logs */}
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div className="text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            Security Audit Log ({events.length})
          </div>
          <div className="flex items-center gap-1.5">
            <select
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className="rounded border border-border-subtle bg-canvas px-1.5 py-0.5 text-[10px] text-ink-secondary"
            >
              <option value="all">All</option>
              <option value="info">Info</option>
              <option value="warn">Warn</option>
              <option value="high">High</option>
              <option value="critical">Critical</option>
            </select>
            <button
              type="button"
              onClick={() => void handleClearAudit()}
              title="Clear audit log"
              className="rounded border border-border-subtle p-1 text-ink-muted hover:text-ink"
            >
              <Trash2 className="h-3 w-3" aria-hidden="true" />
            </button>
          </div>
        </div>
        <div className="max-h-48 divide-y divide-border-subtle overflow-y-auto rounded border border-border-subtle bg-canvas/60 font-mono text-[10px]">
          {events.length === 0 ? (
            <p className="p-3 text-ink-muted">No security audit events recorded yet.</p>
          ) : (
            events.map((ev) => (
              <div key={ev.id} className="flex items-start gap-2 px-2.5 py-1.5">
                <span
                  className={`w-12 shrink-0 uppercase ${
                    ev.severity === "critical" || ev.severity === "high"
                      ? "text-err"
                      : ev.severity === "warn"
                        ? "text-warn"
                        : "text-accent"
                  }`}
                >
                  {ev.severity}
                </span>
                <span className="shrink-0 text-ink-muted">{ev.event}</span>
                <span className="min-w-0 flex-1 break-words text-ink-secondary">{ev.message}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
