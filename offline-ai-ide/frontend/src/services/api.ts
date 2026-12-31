declare global {
  interface Window {
    __OFFLINE_IDE_API_BASE__?: string;
  }
}

const envBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").trim().replace(/\/+$/, "");

function detectRuntimeBaseUrl(): string {
  if (envBaseUrl) {
    return envBaseUrl;
  }
  if (typeof window !== "undefined") {
    if (window.__OFFLINE_IDE_API_BASE__) {
      return window.__OFFLINE_IDE_API_BASE__.trim().replace(/\/+$/, "");
    }
    const isTauri =
      "__TAURI_INTERNALS__" in window ||
      window.location.protocol === "tauri:" ||
      window.location.hostname === "tauri.localhost";
    if (isTauri) {
      return "http://127.0.0.1:8000";
    }
  }
  return "";
}

export function getApiBaseUrl(): string {
  return detectRuntimeBaseUrl();
}

export function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${getApiBaseUrl()}${normalizedPath}`;
}

export async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(buildApiUrl(path), {
    ...init,
    headers: {
      Accept: "application/json",
      ...init?.headers,
    },
  });

  if (!response.ok) {
    throw new Error(`HTTP ${response.status} ${response.statusText}`.trim());
  }

  return (await response.json()) as T;
}
