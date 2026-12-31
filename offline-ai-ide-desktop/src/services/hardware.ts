import { invoke } from "@tauri-apps/api/core";
import { isTauriRuntime } from "./config";

const DEFAULT_HW_API_BASE = "http://127.0.0.1:8010";

let cachedBaseUrl: string | null = null;

async function getApiBase(): Promise<string> {
  if (cachedBaseUrl) return cachedBaseUrl;
  if (isTauriRuntime()) {
    try {
      const url = await invoke<string>("get_backend_url");
      if (url) {
        cachedBaseUrl = url.replace(/\/+$/, "");
        return cachedBaseUrl;
      }
    } catch {
      // fall through
    }
  }
  cachedBaseUrl = DEFAULT_HW_API_BASE;
  return cachedBaseUrl;
}

export interface CpuInfo {
  manufacturer: string;
  model: string;
  physical_cores: number | null;
  logical_processors: number | null;
  utilisation_percent: number | null;
  architecture: string;
  errors: string[];
}

export interface MemoryInfo {
  total_bytes: number | null;
  available_bytes: number | null;
  used_bytes: number | null;
  used_percent: number | null;
  source: string;
  errors: string[];
}

export interface GpuInfo {
  id: string;
  vendor: string;
  name: string;
  is_integrated: boolean;
  dedicated_vram_bytes: number | null;
  shared_memory_bytes: number | null;
  used_vram_bytes: number | null;
  gpu_utilisation_percent: number | null;
  vram_utilisation_percent: number | null;
  driver_version: string | null;
  driver_status: string;
  architecture: string | null;
  cuda_available: boolean;
  compatible: boolean;
  acceleration_tier: string;
  acceleration_status: string;
  source: string;
}

export interface StorageDrive {
  device: string;
  label: string;
  filesystem: string;
  total_bytes: number | null;
  free_bytes: number | null;
  used_bytes: number | null;
  used_percent: number | null;
}

export interface SystemInfo {
  os_family: string;
  caption: string;
  version: string;
  build: string | null;
  architecture: string;
  hostname: string;
  python_version: string;
}

export interface HardwareSnapshot {
  scanned_at: string;
  system: SystemInfo;
  cpu: CpuInfo;
  memory: MemoryInfo;
  gpus: GpuInfo[];
  gpu_count: number;
  gpu_diagnostics: Record<string, unknown>;
  storage: { drives: StorageDrive[]; source: string; errors: string[] };
  errors: string[];
}

export type GpuSelectionMode = "auto" | "manual" | "cpu_only";

export interface GpuSelection {
  mode: GpuSelectionMode;
  preferred_gpu_id: string | null;
}

export interface CompatibilityAnalysis {
  suitable_for_local_ai: boolean;
  rating: string;
  recommended_model_size: string;
  estimated_usable_gpu_memory_bytes: number;
  estimated_usable_gpu_memory_gb: number;
  estimated_usable_ram_bytes: number;
  estimated_usable_ram_gb: number;
  effective_budget_gb: number;
  gpu_acceleration_available: boolean;
  cpu_offloading_required: boolean;
  selected_gpu_id: string | null;
  selected_gpu_name: string;
  selection_mode: GpuSelectionMode;
  notes: string[];
}

export interface HardwarePayload {
  snapshot: HardwareSnapshot;
  last_scan_time: string;
  gpu_selection: GpuSelection;
  compatibility: CompatibilityAnalysis;
  db_path: string;
}

export interface HardwareLiveTick {
  timestamp: string;
  cpu_utilisation_percent: number | null;
  memory: MemoryInfo;
  gpu_count: number;
}

export async function fetchHardware(): Promise<HardwarePayload> {
  const base = await getApiBase();
  const res = await fetch(`${base}/api/hardware`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Hardware API returned HTTP ${res.status}`);
  return (await res.json()) as HardwarePayload;
}

export async function triggerHardwareScan(): Promise<HardwarePayload> {
  const base = await getApiBase();
  const res = await fetch(`${base}/api/hardware/scan`, { method: "POST" });
  if (!res.ok) throw new Error(`Hardware scan failed (HTTP ${res.status})`);
  return (await res.json()) as HardwarePayload;
}

export async function fetchHardwareLive(): Promise<HardwareLiveTick> {
  const base = await getApiBase();
  const res = await fetch(`${base}/api/hardware/live`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Live telemetry returned HTTP ${res.status}`);
  return (await res.json()) as HardwareLiveTick;
}

export async function updateGpuSelection(
  mode: GpuSelectionMode,
  preferredGpuId: string | null = null,
): Promise<{ gpu_selection: GpuSelection; compatibility: CompatibilityAnalysis }> {
  const base = await getApiBase();
  const res = await fetch(`${base}/api/hardware/gpu-selection`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, preferred_gpu_id: preferredGpuId }),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err.detail) detail = err.detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return (await res.json()) as { gpu_selection: GpuSelection; compatibility: CompatibilityAnalysis };
}
