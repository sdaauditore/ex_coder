import { buildApiUrl, fetchJson } from "./api";

export type ApprovalPolicyMode = "strict" | "standard" | "workspace_only";

export interface SecurityPolicyDTO {
  approval_policy: ApprovalPolicyMode;
  auto_backup_enabled: boolean;
  backup_retention_count: number;
  max_command_timeout_seconds: number;
  max_file_size_mb: number;
  allow_shell_execution: boolean;
  allow_python_execution: boolean;
  max_concurrent_agent_runs: number;
  block_destructive_without_confirm: boolean;
}

export interface AuditEventDTO {
  id: string;
  timestamp: string;
  event: string;
  severity: "info" | "warn" | "high" | "critical";
  actor: string;
  target: string | null;
  message: string;
}

export interface BackupEntryDTO {
  id: string;
  path: string;
  type: "file" | "folder";
  reason: string;
  size_bytes: number;
  created_at: string;
}

export interface IntegrityReportDTO {
  database: {
    ok: boolean;
    status: string;
    integrity: string[];
    journal_mode?: string;
    foreign_keys?: boolean;
    sqlite_version?: string;
    schema_version?: number;
    size_bytes?: number;
    path: string;
  };
  terminal_sessions_active: number;
  agent_runs_tracked: number;
  policy: SecurityPolicyDTO;
}

async function sendJson<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(buildApiUrl(path), {
    method,
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchSecurityPolicy(): Promise<SecurityPolicyDTO> {
  const data = await fetchJson<{ policy: SecurityPolicyDTO }>("/api/security/policy", { cache: "no-store" });
  return data.policy;
}

export async function updateSecurityPolicy(patch: Partial<SecurityPolicyDTO>): Promise<SecurityPolicyDTO> {
  const data = await sendJson<{ policy: SecurityPolicyDTO }>("PUT", "/api/security/policy", patch);
  return data.policy;
}

export async function fetchAuditLogs(severity = "all", limit = 100): Promise<AuditEventDTO[]> {
  const data = await fetchJson<{ events: AuditEventDTO[] }>(
    `/api/security/audit-logs?severity=${encodeURIComponent(severity)}&limit=${limit}`,
    { cache: "no-store" },
  );
  return data.events;
}

export async function clearAuditLogs(): Promise<void> {
  await sendJson("POST", "/api/security/audit-logs/clear", {});
}

export async function fetchBackups(limit = 50): Promise<BackupEntryDTO[]> {
  const data = await fetchJson<{ backups: BackupEntryDTO[] }>(`/api/security/backups?limit=${limit}`, {
    cache: "no-store",
  });
  return data.backups;
}

export async function restoreBackup(backupId: string): Promise<{ restored: string; path: string }> {
  return sendJson("POST", `/api/security/backups/${encodeURIComponent(backupId)}/restore`, {
    confirm: true,
  });
}

export async function fetchIntegrityReport(): Promise<IntegrityReportDTO> {
  return fetchJson<IntegrityReportDTO>("/api/security/integrity", { cache: "no-store" });
}
