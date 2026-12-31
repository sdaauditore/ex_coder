import { buildApiUrl, fetchJson } from "./api";

export interface DetectedFrameworkDTO {
  id: string;
  label: string;
  environment: string;
  command: string;
  argv: string[];
  cwd: string;
  available: boolean;
  unavailable_reason: string | null;
  evidence: string[];
  notes: string | null;
  is_default: boolean;
}

export interface ToolAvailabilityEntry {
  available: boolean;
  path: string | null;
}

export interface TestDetectionDTO {
  workspace_root: string;
  frameworks: DetectedFrameworkDTO[];
  tools: Record<string, ToolAvailabilityEntry>;
}

export interface TestFailureDTO {
  test_name: string;
  file: string | null;
  line: number | null;
  column: number | null;
  error_type: string;
  message: string;
  snippet: string;
}

export type TestRunStatus = "passed" | "failed" | "error" | "unavailable";

export interface TestRunRecordDTO {
  run_id: string;
  workspace_root: string;
  framework: string;
  environment: string;
  command: string;
  cwd: string;
  target: string;
  status: TestRunStatus;
  ok: boolean;
  exit_code: number | null;
  passed_count: number;
  failed_count: number;
  skipped_count: number;
  error_count: number;
  summary: string;
  failures: TestFailureDTO[];
  located_files: string[];
  stdout: string;
  stderr: string;
  duration_ms: number;
  previous_run_id: string | null;
  resolved: boolean | null;
  timestamp: string;
}

export interface SuggestedFixDTO {
  file?: string;
  explanation?: string;
  target?: string;
  replacement?: string;
}

export interface FailureAnalysisDTO {
  run_id: string;
  summary: string;
  root_cause: string;
  likely_files: string[];
  suggested_fixes: SuggestedFixDTO[];
  verification_command: string;
  raw_response: string;
  model?: string | null;
  error?: string;
}

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(buildApiUrl(path), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const data = (await response.json()) as { detail?: string };
      if (data.detail) detail = data.detail;
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function detectTestFrameworks(): Promise<TestDetectionDTO> {
  return fetchJson<TestDetectionDTO>("/api/testing/detect", { cache: "no-store" });
}

export async function runTests(params: {
  framework?: string;
  target?: string;
  cwd?: string;
  timeout_seconds?: number;
  previous_run_id?: string | null;
}): Promise<TestRunRecordDTO> {
  return postJson<TestRunRecordDTO>("/api/testing/run", {
    framework: params.framework ?? "auto",
    target: params.target ?? "",
    cwd: params.cwd ?? "",
    timeout_seconds: params.timeout_seconds ?? 120,
    previous_run_id: params.previous_run_id ?? null,
  });
}

export async function fetchTestRuns(limit = 20): Promise<TestRunRecordDTO[]> {
  const data = await fetchJson<{ runs: TestRunRecordDTO[] }>(`/api/testing/runs?limit=${limit}`, {
    cache: "no-store",
  });
  return data.runs;
}

export async function analyzeTestFailure(runId: string): Promise<FailureAnalysisDTO> {
  return postJson<FailureAnalysisDTO>("/api/testing/analyze", { run_id: runId });
}

export async function clearTestRuns(): Promise<void> {
  await postJson("/api/testing/clear", {});
}
