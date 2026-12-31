import { buildApiUrl, fetchJson, getApiBaseUrl } from "./api";

export type ShellType = "powershell" | "cmd" | "bash";
export type TerminalStatus = "idle" | "running" | "timed_out" | "terminated" | "error";

export interface ShellInfo {
  id: ShellType;
  label: string;
  executable: string | null;
  available: boolean;
}

export interface TerminalEvent {
  type:
    | "session"
    | "history"
    | "command_start"
    | "stdout"
    | "stderr"
    | "command_end"
    | "cwd"
    | "error"
    | "pong";
  session_id?: string;
  session?: TerminalSessionDTO;
  events?: TerminalEvent[];
  command?: string;
  data?: string;
  cwd?: string;
  shell?: ShellType;
  status?: TerminalStatus;
  exit_code?: number | null;
  timeout_seconds?: number;
  message?: string;
  timestamp?: string;
}

export interface TerminalSessionDTO {
  session_id: string;
  title: string;
  shell: ShellType;
  executable: string;
  workspace_root: string;
  cwd: string;
  timeout_seconds: number;
  status: TerminalStatus;
  last_exit_code: number | null;
  last_command: string | null;
  created_at: string;
  updated_at: string;
  history_count: number;
  history?: TerminalEvent[];
}

export function buildTerminalWsUrl(sessionId: string): string {
  const configured = getApiBaseUrl();
  if (configured) {
    const wsBase = configured.replace(/^http/i, "ws");
    return `${wsBase}/api/terminal/ws/${encodeURIComponent(sessionId)}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${window.location.host}/api/terminal/ws/${encodeURIComponent(sessionId)}`;
}

export async function fetchAvailableShells(): Promise<ShellInfo[]> {
  const data = await fetchJson<{ shells: ShellInfo[] }>("/api/terminal/shells", {
    cache: "no-store",
  });
  return data.shells;
}

export async function fetchTerminalSessions(): Promise<TerminalSessionDTO[]> {
  const data = await fetchJson<{ sessions: TerminalSessionDTO[] }>("/api/terminal/sessions", {
    cache: "no-store",
  });
  return data.sessions;
}

export async function createTerminalSession(payload: {
  shell?: ShellType;
  subdir?: string;
  title?: string;
  timeout_seconds?: number;
}): Promise<TerminalSessionDTO> {
  const response = await fetch(buildApiUrl("/api/terminal/sessions"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await response.json()) as TerminalSessionDTO;
}

export async function updateTerminalSession(
  sessionId: string,
  patch: { title?: string; timeout_seconds?: number },
): Promise<TerminalSessionDTO> {
  return fetchJson<TerminalSessionDTO>(`/api/terminal/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export async function terminateTerminalCommand(sessionId: string): Promise<boolean> {
  const data = await fetchJson<{ terminated: boolean }>(
    `/api/terminal/sessions/${encodeURIComponent(sessionId)}/terminate`,
    { method: "POST" },
  );
  return data.terminated;
}

export async function closeTerminalSession(sessionId: string): Promise<void> {
  await fetch(buildApiUrl(`/api/terminal/sessions/${encodeURIComponent(sessionId)}`), {
    method: "DELETE",
  });
}
