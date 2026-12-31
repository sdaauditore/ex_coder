import { buildApiUrl } from "./api";

export interface DatabaseHealth {
  status: "ok" | "error";
  engine: string;
  sqlite_version?: string;
  schema_version?: number;
  path: string;
  error?: string;
}

export interface RuntimeInfo {
  python_version: string;
  platform: string;
  host: string;
  port: number;
}

export interface BackendHealth {
  status: "ok" | "degraded";
  service: string;
  app_name: string;
  version: string;
  offline_mode: boolean;
  timestamp: string;
  database: DatabaseHealth;
  runtime: RuntimeInfo;
  modules: Record<string, string>;
}

export async function checkBackendHealth(signal?: AbortSignal): Promise<BackendHealth> {
  const response = await fetch(buildApiUrl("/api/health"), {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error(`Backend returned non-JSON response (HTTP ${response.status}).`);
  }

  if (!response.ok && response.status !== 503) {
    throw new Error(`Backend health check failed (HTTP ${response.status}).`);
  }

  return payload as BackendHealth;
}
