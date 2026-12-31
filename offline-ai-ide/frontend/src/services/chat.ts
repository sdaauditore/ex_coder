import { buildApiUrl, fetchJson } from "./api";

export interface FileContextItem {
  path: string;
  content?: string | null;
}

export interface SelectionContextItem {
  path: string;
  content: string;
  start_line?: number;
  end_line?: number;
}

export interface ContextSourceDTO {
  kind: "architecture" | "attached_file" | "selection" | "relevant_file" | "error";
  label: string;
  path: string | null;
  chars: number;
  truncated: boolean;
}

export interface ContextMetadataDTO {
  sources: ContextSourceDTO[];
  total_chars: number;
  budget_chars: number;
}

export interface StreamChatPayload {
  messages: Array<{ role: "system" | "user" | "assistant"; content: string }>;
  model?: string | null;
  mode?: string;
  attached_files?: FileContextItem[];
  selection?: SelectionContextItem | null;
  error_context?: string | null;
  include_project_context?: boolean;
  include_architecture?: boolean;
  max_context_chars?: number;
}

export interface ChatStreamEvent {
  type: "context" | "status" | "delta" | "done" | "error";
  state?: "loading" | "generating";
  content?: string;
  model?: string;
  error?: string;
  sources?: ContextSourceDTO[];
  total_chars?: number;
  budget_chars?: number;
  eval_count?: number;
  eval_duration_ms?: number;
  load_duration_ms?: number;
  tokens_per_sec?: number;
}

export async function previewChatContext(payload: {
  query: string;
  mode?: string;
  attached_files?: FileContextItem[];
  selection?: SelectionContextItem | null;
  error_context?: string | null;
  include_project_context?: boolean;
  include_architecture?: boolean;
  max_context_chars?: number;
}): Promise<ContextMetadataDTO> {
  return fetchJson<ContextMetadataDTO>("/api/chat/context-preview", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function streamChatCompletion(
  payload: StreamChatPayload,
  onEvent: (event: ChatStreamEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(buildApiUrl("/api/chat/stream"), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/x-ndjson",
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok || !response.body) {
    throw new Error(`Chat request failed (HTTP ${response.status}).`);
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
      onEvent(JSON.parse(trimmed) as ChatStreamEvent);
    }
  }

  const tail = buffer.trim();
  if (tail) {
    onEvent(JSON.parse(tail) as ChatStreamEvent);
  }
}
