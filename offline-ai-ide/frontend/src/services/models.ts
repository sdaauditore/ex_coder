import { buildApiUrl, fetchJson } from "./api";

export interface ProviderStatus {
  provider: string;
  display_name: string;
  base_url: string;
  installed: boolean;
  running: boolean;
  version: string | null;
  executable_path: string | null;
  error: string | null;
}

export interface ProviderDescriptor {
  id: string;
  display_name: string;
  base_url: string;
}

export interface InstalledModel {
  name: string;
  provider: string;
  size_bytes: number;
  modified_at: string | null;
  digest: string | null;
  family: string | null;
  parameter_size: string | null;
  quantization_level: string | null;
  format: string | null;
  available: boolean;
  loaded: boolean;
}

export interface RunningModel {
  name: string;
  provider: string;
  size_bytes: number;
  size_vram_bytes: number;
  expires_at: string | null;
  parameter_size: string | null;
  quantization_level: string | null;
}

export interface GenerationState {
  status: "idle" | "loading" | "generating" | "error";
  model: string | null;
  provider: string | null;
  last_error: string | null;
  last_tokens_per_sec: number | null;
  last_duration_ms: number | null;
  updated_at: string;
}

export interface ModelsListResponse {
  provider: ProviderStatus;
  providers?: ProviderDescriptor[];
  default_model: string | null;
  models: InstalledModel[];
  running_models: RunningModel[];
  generation: GenerationState;
  error?: string;
}

export interface SuggestedModel {
  name: string;
  category: "code" | "general";
  family: string;
  parameters: string;
  approx_size: string;
  description: string;
  recommended_for_cpu: boolean;
}

export interface PullProgressEvent {
  status: string;
  digest?: string | null;
  completed?: number | null;
  total?: number | null;
  percent?: number | null;
  done: boolean;
  error?: string | null;
}

export async function fetchModels(signal?: AbortSignal): Promise<ModelsListResponse> {
  return fetchJson<ModelsListResponse>("/api/models", { cache: "no-store", signal });
}

export async function fetchModelCatalog(signal?: AbortSignal): Promise<SuggestedModel[]> {
  const data = await fetchJson<{ suggestions: SuggestedModel[] }>("/api/models/catalog", {
    cache: "no-store",
    signal,
  });
  return data.suggestions;
}

export async function saveDefaultModel(
  model: string | null,
  provider?: string,
): Promise<{ default_model: string | null; provider: string }> {
  return fetchJson("/api/models/default", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ model, provider }),
  });
}

export async function removeModel(
  name: string,
): Promise<{ deleted: string; cleared_default: boolean; default_model: string | null }> {
  return fetchJson(`/api/models/${encodeURIComponent(name)}`, {
    method: "DELETE",
  });
}

export async function pullModelStream(
  name: string,
  onProgress: (event: PullProgressEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(buildApiUrl("/api/models/pull"), {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/x-ndjson" },
    body: JSON.stringify({ name }),
    signal,
  });

  if (!response.ok || !response.body) {
    throw new Error(`Failed to start download (HTTP ${response.status}).`);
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
      const event = JSON.parse(trimmed) as PullProgressEvent;
      onProgress(event);
    }
  }

  const tail = buffer.trim();
  if (tail) {
    onProgress(JSON.parse(tail) as PullProgressEvent);
  }
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let idx = 0;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value >= 10 || idx === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[idx]}`;
}
