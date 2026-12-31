import { buildApiUrl, fetchJson } from "./api";

export type OperatingMode = "ask" | "plan" | "agent";

export interface AgentToolDef {
  name: string;
  description: string;
  risk: "low" | "medium" | "high";
  requires_approval: boolean;
  always_confirm: boolean;
  parameters: Record<string, unknown>;
  required: string[];
}

export interface PlanStepDTO {
  id: number;
  title: string;
  detail: string;
  target_files: string[];
  status: "pending" | "in_progress" | "done" | "error" | "skipped";
}

export interface ExecutionPlanDTO {
  summary: string;
  scope_estimate: string;
  affected_files: string[];
  steps: PlanStepDTO[];
  risks: string[];
  verification: string;
  approved: boolean;
}

export interface TaskTelemetryDTO {
  mode: OperatingMode;
  status: string;
  iteration: number;
  max_iterations: number;
  plan: ExecutionPlanDTO | null;
  current_step_index: number | null;
  files_inspected: string[];
  files_modified: string[];
  commands_executed: Array<{
    tool: string;
    command: string;
    ok: boolean;
    exit_code?: number | null;
    duration_ms: number;
  }>;
  test_results: Array<{
    run_id?: string | null;
    framework: string;
    target: string;
    status?: string;
    ok: boolean;
    exit_code?: number | null;
    duration_ms: number;
    passed_count?: number | null;
    failed_count?: number | null;
    located_files?: string[];
    resolved?: boolean | null;
    summary: string;
  }>;
  errors_encountered: string[];
}

export interface AgentToolLogDTO {
  call_id: string;
  iteration: number;
  tool: string;
  arguments: Record<string, unknown>;
  status: "pending_approval" | "running" | "ok" | "error" | "denied";
  output: string;
  error: string | null;
  duration_ms: number;
  timestamp: string;
}

export interface PendingApprovalDTO {
  approval_id: string;
  tool: string;
  risk: "low" | "medium" | "high";
  always_confirm: boolean;
  risk_reason?: string | null;
  proposed_diff?: string | null;
  arguments: Record<string, unknown>;
}

export type AgentEvent =
  | { type: "run_started"; run_id: string; task: string; mode: OperatingMode; model: string; max_iterations: number }
  | { type: "iteration_start"; run_id: string; iteration: number; max_iterations: number; mode: OperatingMode }
  | { type: "agent_delta"; run_id: string; iteration: number; content: string }
  | { type: "agent_parse_error"; run_id: string; iteration: number; error: string }
  | { type: "checkpoint_created"; run_id: string; checkpoint: { id: string; label: string; kind: string } }
  | { type: "paused"; run_id: string; iteration: number }
  | { type: "resumed"; run_id: string; iteration: number }
  | { type: "plan_ready"; run_id: string; plan: ExecutionPlanDTO }
  | { type: "plan_approved"; run_id: string; mode: OperatingMode }
  | { type: "telemetry_update"; run_id: string; telemetry: TaskTelemetryDTO }
  | { type: "approval_required"; run_id: string; iteration: number; call_id: string; approval: PendingApprovalDTO }
  | { type: "tool_start"; run_id: string; iteration: number; call_id: string; tool: string; arguments: Record<string, unknown> }
  | { type: "tool_result"; run_id: string; iteration?: number; log: AgentToolLogDTO; mutated_fs?: boolean }
  | { type: "error"; run_id?: string; error: string }
  | { type: "run_complete"; run_id: string; mode: OperatingMode; status: string; iteration: number; final_message: string; error?: string | null };

export async function fetchAgentTools(): Promise<AgentToolDef[]> {
  const data = await fetchJson<{ tools: AgentToolDef[] }>("/api/agent/tools", { cache: "no-store" });
  return data.tools;
}

export async function streamAgentRun(
  payload: {
    task: string;
    mode: OperatingMode;
    model?: string | null;
    max_iterations: number;
    auto_approve: boolean;
  },
  onEvent: (event: AgentEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(buildApiUrl("/api/agent/run"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok || !response.body) {
    throw new Error(`Agent run request failed (HTTP ${response.status}).`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      onEvent(JSON.parse(trimmed) as AgentEvent);
    }
  }
  const tail = buffer.trim();
  if (tail) onEvent(JSON.parse(tail) as AgentEvent);
}

export async function pauseAgentRun(runId: string): Promise<void> {
  await fetch(buildApiUrl(`/api/agent/runs/${encodeURIComponent(runId)}/pause`), { method: "POST" });
}

export async function resumeAgentRun(runId: string): Promise<void> {
  await fetch(buildApiUrl(`/api/agent/runs/${encodeURIComponent(runId)}/resume`), { method: "POST" });
}

export async function approveAgentPlan(runId: string, execute = true): Promise<void> {
  const response = await fetch(buildApiUrl(`/api/agent/runs/${encodeURIComponent(runId)}/approve-plan`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ execute }),
  });
  if (!response.ok) {
    throw new Error(`Failed to send plan decision (HTTP ${response.status}).`);
  }
}

export async function resolveAgentApproval(
  runId: string,
  approvalId: string,
  decision: "approve" | "approve_run" | "deny",
): Promise<void> {
  const response = await fetch(buildApiUrl(`/api/agent/runs/${encodeURIComponent(runId)}/approve`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ approval_id: approvalId, decision }),
  });
  if (!response.ok) {
    throw new Error(`Failed to send approval decision (HTTP ${response.status}).`);
  }
}

export async function cancelAgentRun(runId: string): Promise<void> {
  await fetch(buildApiUrl(`/api/agent/runs/${encodeURIComponent(runId)}/cancel`), {
    method: "POST",
  });
}
