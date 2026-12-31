import { buildApiUrl, fetchJson } from "./api";

export interface IndexSummaryDTO {
  indexed: boolean;
  workspace_root: string;
  name?: string;
  file_count: number;
  symbol_count: number;
  languages: Record<string, number>;
  frameworks: string[];
  dependency_files: string[];
  config_files: string[];
  last_indexed_at: string | null;
  engines: {
    tree_sitter: { available: boolean; languages: string[] };
    ripgrep: { available: boolean; path: string | null };
  };
}

export interface IndexRunResultDTO {
  workspace_root: string;
  name: string;
  incremental: boolean;
  files_scanned: number;
  files_indexed: number;
  files_skipped_unchanged: number;
  files_removed: number;
  total_files: number;
  total_symbols: number;
  languages: Record<string, number>;
  frameworks: string[];
  dependency_files: string[];
  config_files: string[];
  parsers_used: string[];
  duration_ms: number;
  last_indexed_at: string;
}

export interface IndexedSymbolDTO {
  path: string;
  name: string;
  kind: string;
  line: number;
  end_line: number;
  signature: string;
  parent_name: string | null;
  parser: string;
}

export interface MemoryEntryDTO {
  id: number;
  workspace_root: string;
  category: string;
  title: string;
  content: string;
  source: string;
  created_at: string;
  updated_at: string;
}

export async function fetchIndexStatus(): Promise<IndexSummaryDTO> {
  return fetchJson<IndexSummaryDTO>("/api/index/status", { cache: "no-store" });
}

export async function runProjectIndex(incremental = true): Promise<IndexRunResultDTO> {
  return fetchJson<IndexRunResultDTO>("/api/index/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ incremental }),
  });
}

export async function searchProjectIndex(
  q: string,
  kind?: string,
): Promise<{ symbols: IndexedSymbolDTO[]; files: Array<{ path: string; language: string; line_count: number }> }> {
  const params = new URLSearchParams({ q });
  if (kind) params.set("kind", kind);
  return fetchJson(`/api/index/search?${params.toString()}`, { cache: "no-store" });
}

export async function fetchMemoryEntries(
  category?: string,
  q?: string,
): Promise<{ categories: string[]; entries: MemoryEntryDTO[] }> {
  const params = new URLSearchParams();
  if (category) params.set("category", category);
  if (q) params.set("q", q);
  const qs = params.toString();
  return fetchJson(`/api/memory${qs ? `?${qs}` : ""}`, { cache: "no-store" });
}

export async function addMemoryEntry(payload: {
  category: string;
  title: string;
  content: string;
}): Promise<MemoryEntryDTO> {
  return fetchJson<MemoryEntryDTO>("/api/memory", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateMemoryEntry(
  id: number,
  patch: { category?: string; title?: string; content?: string },
): Promise<MemoryEntryDTO> {
  return fetchJson<MemoryEntryDTO>(`/api/memory/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
}

export async function deleteMemoryEntry(id: number): Promise<void> {
  await fetch(buildApiUrl(`/api/memory/${id}`), { method: "DELETE" });
}

export async function clearProjectMemory(category?: string): Promise<{ cleared: number }> {
  const response = await fetch(buildApiUrl("/api/memory"), {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ category: category || null, confirm: true }),
  });
  if (!response.ok) throw new Error(`Failed to clear memory (HTTP ${response.status}).`);
  return (await response.json()) as { cleared: number };
}
