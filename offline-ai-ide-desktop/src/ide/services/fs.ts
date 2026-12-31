import { buildApiUrl, fetchJson } from "./api";

export interface WorkspaceInfo {
  open: boolean;
  name: string | null;
  root_path: string | null;
  recent_workspaces: string[];
  ignored_directories: string[];
}

export interface BrowseResponse {
  current: string;
  parent: string | null;
  roots: string[];
  directories: Array<{ name: string; path: string }>;
}

export interface FsTreeNode {
  name: string;
  path: string;
  type: "file" | "folder";
  size_bytes?: number;
  mtime_ns?: number;
  children?: FsTreeNode[];
}

export interface FsTreeResponse {
  root_path: string;
  name: string;
  base: string;
  tree: FsTreeNode[];
  entry_count: number;
  truncated: boolean;
  ignored_directories: string[];
}

export interface FsReadFileResponse {
  path: string;
  content: string;
  encoding: string;
  size_bytes: number;
  mtime_ns: number;
  sha256: string;
  readonly: boolean;
}

export interface FsWriteFileResponse {
  path: string;
  encoding: string;
  size_bytes: number;
  mtime_ns: number;
  sha256: string;
}

export interface FsFileStat {
  exists: boolean;
  is_file?: boolean;
  size_bytes?: number;
  mtime_ns?: number;
  error?: string;
}

export interface FileSearchResult {
  path: string;
  name: string;
  size_bytes: number;
}

export interface ContentSearchGroup {
  path: string;
  matches: Array<{ line: number; column: number; text: string }>;
}

export class FsConflictError extends Error {
  diskMtimeNs: number | null;
  diskSha256: string | null;

  constructor(message: string, diskMtimeNs: number | null = null, diskSha256: string | null = null) {
    super(message);
    this.name = "FsConflictError";
    this.diskMtimeNs = diskMtimeNs;
    this.diskSha256 = diskSha256;
  }
}

async function parseError(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: string };
    return data.detail ?? `HTTP ${response.status} ${response.statusText}`.trim();
  } catch {
    return `HTTP ${response.status} ${response.statusText}`.trim();
  }
}

export async function getWorkspaceInfo(): Promise<WorkspaceInfo> {
  return fetchJson<WorkspaceInfo>("/api/fs/workspace", { cache: "no-store" });
}

export async function openBackendWorkspace(path: string): Promise<WorkspaceInfo> {
  const response = await fetch(buildApiUrl("/api/fs/workspace/open"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ path }),
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as WorkspaceInfo;
}

export async function browseDirectories(path?: string): Promise<BrowseResponse> {
  const qs = path ? `?path=${encodeURIComponent(path)}` : "";
  const response = await fetch(buildApiUrl(`/api/fs/browse${qs}`), { cache: "no-store" });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as BrowseResponse;
}

export async function getWorkspaceTree(path = ""): Promise<FsTreeResponse> {
  const qs = path ? `?path=${encodeURIComponent(path)}` : "";
  const response = await fetch(buildApiUrl(`/api/fs/tree${qs}`), { cache: "no-store" });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as FsTreeResponse;
}

export async function readWorkspaceFile(path: string): Promise<FsReadFileResponse> {
  const response = await fetch(
    buildApiUrl(`/api/fs/file?path=${encodeURIComponent(path)}`),
    { cache: "no-store" },
  );
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as FsReadFileResponse;
}

export async function writeWorkspaceFile(payload: {
  path: string;
  content: string;
  encoding?: string;
  expected_mtime_ns?: number | null;
  force?: boolean;
}): Promise<FsWriteFileResponse> {
  const response = await fetch(buildApiUrl("/api/fs/file"), {
    method: "PUT",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify(payload),
  });
  if (response.status === 409) {
    const data = (await response.json()) as {
      detail?: string;
      disk_mtime_ns?: number | null;
      disk_sha256?: string | null;
    };
    throw new FsConflictError(
      data.detail ?? "File was modified externally on disk.",
      data.disk_mtime_ns ?? null,
      data.disk_sha256 ?? null,
    );
  }
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as FsWriteFileResponse;
}

export async function createWorkspaceFile(
  path: string,
  content = "",
  encoding = "utf-8",
): Promise<FsWriteFileResponse> {
  const response = await fetch(buildApiUrl("/api/fs/file"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ path, content, encoding }),
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as FsWriteFileResponse;
}

export async function createWorkspaceFolder(path: string): Promise<{ path: string; type: string }> {
  const response = await fetch(buildApiUrl("/api/fs/folder"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ path }),
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as { path: string; type: string };
}

export async function renameWorkspaceEntry(
  old_path: string,
  new_path: string,
): Promise<{ old_path: string; new_path: string; type: string }> {
  const response = await fetch(buildApiUrl("/api/fs/rename"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ old_path, new_path }),
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as { old_path: string; new_path: string; type: string };
}

export async function deleteWorkspaceEntry(
  path: string,
  confirm: boolean,
): Promise<{ deleted: string; type: string }> {
  const response = await fetch(buildApiUrl("/api/fs/entry"), {
    method: "DELETE",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ path, confirm }),
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as { deleted: string; type: string };
}

export async function statWorkspaceFiles(
  paths: string[],
): Promise<Record<string, FsFileStat>> {
  const response = await fetch(buildApiUrl("/api/fs/stat"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ paths }),
  });
  if (!response.ok) throw new Error(await parseError(response));
  const data = (await response.json()) as { files: Record<string, FsFileStat> };
  return data.files;
}

export async function searchWorkspaceFiles(
  query: string,
  limit = 100,
): Promise<FileSearchResult[]> {
  const response = await fetch(
    buildApiUrl(`/api/fs/search/files?q=${encodeURIComponent(query)}&limit=${limit}`),
    { cache: "no-store" },
  );
  if (!response.ok) throw new Error(await parseError(response));
  const data = (await response.json()) as { results: FileSearchResult[] };
  return data.results;
}

export async function searchWorkspaceContent(params: {
  q: string;
  case_sensitive?: boolean;
  whole_word?: boolean;
  regex?: boolean;
  limit?: number;
}): Promise<{ groups: ContentSearchGroup[]; total_matches: number }> {
  const search = new URLSearchParams({
    q: params.q,
    case_sensitive: String(Boolean(params.case_sensitive)),
    whole_word: String(Boolean(params.whole_word)),
    regex: String(Boolean(params.regex)),
    limit: String(params.limit ?? 200),
  });
  const response = await fetch(buildApiUrl(`/api/fs/search/content?${search.toString()}`), {
    cache: "no-store",
  });
  if (!response.ok) throw new Error(await parseError(response));
  return (await response.json()) as { groups: ContentSearchGroup[]; total_matches: number };
}
