import { buildApiUrl, fetchJson } from "./api";

export interface GitFileEntry {
  path: string;
  status: string;
  kind: "modified" | "added" | "deleted" | "renamed" | "untracked";
}

export interface GitStatusDTO {
  is_repo: boolean;
  repo_root?: string;
  branch: string | null;
  head: string | null;
  staged: GitFileEntry[];
  unstaged: GitFileEntry[];
  untracked: GitFileEntry[];
  clean: boolean;
  git_available: boolean;
}

export interface GitCommitDTO {
  hash: string;
  short_hash: string;
  author: string;
  date: string;
  subject: string;
}

export interface GitCheckpointDTO {
  id: string;
  label: string;
  kind: "git_ref" | "git_head" | "file_snapshot";
  commit?: string;
  file_count?: number;
  created_at: string;
}

export interface CodeReviewFindingDTO {
  severity: "critical" | "warning" | "info";
  category: "bug" | "security" | "performance" | "duplicate_code" | "logic" | "maintainability";
  file?: string;
  line?: number;
  title: string;
  description: string;
  suggestion?: string;
}

export interface CodeReviewResultDTO {
  summary: string;
  findings: CodeReviewFindingDTO[];
  raw_response: string;
  model?: string | null;
  scope?: string;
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
      // ignore
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchGitStatus(): Promise<GitStatusDTO> {
  return fetchJson<GitStatusDTO>("/api/git/status", { cache: "no-store" });
}

export async function fetchGitDiff(path?: string, staged = false): Promise<{ diff: string }> {
  const params = new URLSearchParams({ staged: String(staged) });
  if (path) params.set("path", path);
  return fetchJson(`/api/git/diff?${params.toString()}`, { cache: "no-store" });
}

export async function gitStage(paths?: string[], all = false): Promise<GitStatusDTO> {
  return postJson<GitStatusDTO>("/api/git/stage", { paths: paths ?? [], all });
}

export async function gitUnstage(paths?: string[], all = false): Promise<GitStatusDTO> {
  return postJson<GitStatusDTO>("/api/git/unstage", { paths: paths ?? [], all });
}

export async function gitCommit(message: string): Promise<{ commit: string; status: GitStatusDTO }> {
  return postJson("/api/git/commit", { message });
}

export async function fetchGitLog(limit = 25): Promise<GitCommitDTO[]> {
  const data = await fetchJson<{ commits: GitCommitDTO[] }>(`/api/git/log?limit=${limit}`, {
    cache: "no-store",
  });
  return data.commits;
}

export async function gitRevertFile(path: string, confirm = true): Promise<GitStatusDTO> {
  const res = await postJson<{ status: GitStatusDTO }>("/api/git/revert", { path, confirm });
  return res.status;
}

export async function fetchCheckpoints(): Promise<GitCheckpointDTO[]> {
  const data = await fetchJson<{ checkpoints: GitCheckpointDTO[] }>("/api/git/checkpoints", {
    cache: "no-store",
  });
  return data.checkpoints;
}

export async function createCheckpoint(label = "manual"): Promise<GitCheckpointDTO> {
  return postJson<GitCheckpointDTO>("/api/git/checkpoints", { label });
}

export async function restoreCheckpoint(id: string, confirm = true): Promise<void> {
  await postJson(`/api/git/checkpoints/${encodeURIComponent(id)}/restore`, { confirm });
}

export async function runAiCodeReview(params: {
  path?: string;
  staged?: boolean;
}): Promise<CodeReviewResultDTO> {
  return postJson<CodeReviewResultDTO>("/api/git/review", params);
}
