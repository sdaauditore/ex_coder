import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Cpu,
  HardDrive,
  Info,
  Loader2,
  MemoryStick,
  Monitor,
  RefreshCw,
  ShieldCheck,
  Zap,
} from "lucide-react";
import {
  fetchHardware,
  fetchHardwareLive,
  triggerHardwareScan,
  updateGpuSelection,
  type GpuInfo,
  type GpuSelectionMode,
  type HardwarePayload,
} from "../services/hardware";
import type { ScreenId } from "../types/app";

interface HardwareSetupScreenProps {
  onNavigate: (screen: ScreenId) => void;
}

function formatGiB(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "Unavailable";
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function HardwareSetupScreen({ onNavigate }: HardwareSetupScreenProps) {
  const [payload, setPayload] = useState<HardwarePayload | null>(null);
  const [scanning, setScanning] = useState(false);
  const [savingSelection, setSavingSelection] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [liveCpu, setLiveCpu] = useState<number | null>(null);
  const [liveUsedPct, setLiveUsedPct] = useState<number | null>(null);
  const [liveAvailBytes, setLiveAvailBytes] = useState<number | null>(null);
  const [liveUsedBytes, setLiveUsedBytes] = useState<number | null>(null);

  const load = useCallback(async (forceScan: boolean) => {
    setScanning(true);
    setError(null);
    try {
      const data = forceScan ? await triggerHardwareScan() : await fetchHardware();
      setPayload(data);
      setLiveCpu(data.snapshot.cpu.utilisation_percent);
      setLiveUsedPct(data.snapshot.memory.used_percent);
      setLiveAvailBytes(data.snapshot.memory.available_bytes);
      setLiveUsedBytes(data.snapshot.memory.used_bytes);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Hardware backend is unreachable. Ensure the local Python backend is running.",
      );
    } finally {
      setScanning(false);
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  // Lightweight live CPU/RAM refresh every 3 seconds.
  useEffect(() => {
    if (!payload) return;
    const timer = window.setInterval(() => {
      void fetchHardwareLive()
        .then((tick) => {
          setLiveCpu(tick.cpu_utilisation_percent);
          setLiveUsedPct(tick.memory.used_percent);
          setLiveAvailBytes(tick.memory.available_bytes);
          setLiveUsedBytes(tick.memory.used_bytes);
        })
        .catch(() => {});
    }, 3000);
    return () => window.clearInterval(timer);
  }, [payload]);

  const handleSelectGpu = async (mode: GpuSelectionMode, gpuId: string | null = null) => {
    setSavingSelection(true);
    setError(null);
    try {
      const res = await updateGpuSelection(mode, gpuId);
      setPayload((prev) =>
        prev
          ? { ...prev, gpu_selection: res.gpu_selection, compatibility: res.compatibility }
          : prev,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save GPU selection.");
    } finally {
      setSavingSelection(false);
    }
  };

  const snap = payload?.snapshot;
  const compat = payload?.compatibility;
  const sel = payload?.gpu_selection;

  return (
    <div className="flex h-full flex-col overflow-y-auto p-6">
      <div className="mx-auto w-full max-w-5xl space-y-5">
        {/* Header */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-[11px] font-medium uppercase tracking-wider text-accent">
              <span>Step 02 · Real Hardware Detection</span>
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] normal-case ${
                  scanning
                    ? "border-accent/40 bg-accent-soft text-accent"
                    : error
                      ? "border-warn/40 bg-warn/10 text-warn"
                      : "border-ok/40 bg-ok/10 text-ok"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    scanning ? "animate-pulse bg-accent" : error ? "bg-warn" : "bg-ok"
                  }`}
                />
                {scanning ? "Scanning…" : error ? "Detection error" : "Live"}
              </span>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight text-ink">
              Hardware Setup & GPU Selection
            </h1>
            <p className="text-xs text-ink-secondary">
              Real telemetry read from this Windows host. Last scanned:{" "}
              <span className="font-mono text-ink">
                {payload?.last_scan_time
                  ? new Date(payload.last_scan_time).toLocaleString()
                  : "Not yet"}
              </span>
            </p>
          </div>

          <button
            type="button"
            disabled={scanning}
            onClick={() => void load(true)}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-strong bg-surface-elevated px-3.5 py-2 text-xs font-medium text-ink transition-colors hover:bg-surface-hover disabled:opacity-50"
          >
            {scanning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Rescan Hardware
          </button>
        </div>

        {/* Error banner */}
        {error && (
          <div className="flex items-start gap-2.5 rounded-lg border border-warn/40 bg-warn/10 p-3.5 text-xs text-warn">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <div className="space-y-1">
              <div className="font-medium">Could not read hardware telemetry</div>
              <p className="text-ink-secondary">{error}</p>
            </div>
          </div>
        )}

        {/* Loading state */}
        {!snap && scanning && (
          <div className="flex items-center justify-center gap-2 rounded-lg border border-border-subtle bg-surface p-12 text-xs text-ink-muted">
            <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden="true" />
            <span>Detecting CPU, RAM, GPUs, storage, and operating system…</span>
          </div>
        )}

        {snap && compat && sel && (
          <>
            {/* Hardware detection warnings (honest) */}
            {snap.errors.length > 0 && (
              <div className="rounded-lg border border-warn/30 bg-warn/5 p-3 text-xs text-warn">
                <ul className="list-disc space-y-0.5 pl-4">
                  {snap.errors.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
            )}

            {/* Compatibility Analysis Card */}
            <div className="rounded-lg border border-border-strong bg-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-subtle pb-3">
                <div className="flex items-center gap-2">
                  <ShieldCheck
                    className={`h-4 w-4 ${compat.suitable_for_local_ai ? "text-ok" : "text-warn"}`}
                    aria-hidden="true"
                  />
                  <span className="text-sm font-semibold text-ink">
                    Local AI Compatibility Analysis
                  </span>
                </div>
                <span
                  className={`rounded-full border px-2.5 py-0.5 font-mono text-[11px] font-medium ${
                    compat.suitable_for_local_ai
                      ? "border-ok/40 bg-ok/10 text-ok"
                      : "border-warn/40 bg-warn/10 text-warn"
                  }`}
                >
                  {compat.rating}
                </span>
              </div>

              <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-md bg-canvas/70 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-ink-muted">
                    Recommended Model
                  </div>
                  <div className="mt-1 text-xs font-medium text-ink">
                    {compat.recommended_model_size}
                  </div>
                </div>
                <div className="rounded-md bg-canvas/70 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-ink-muted">
                    Usable GPU Memory
                  </div>
                  <div className="mt-1 font-mono text-xs font-medium text-ink">
                    {compat.estimated_usable_gpu_memory_gb > 0
                      ? `${compat.estimated_usable_gpu_memory_gb.toFixed(2)} GB`
                      : "0 GB (CPU mode)"}
                  </div>
                </div>
                <div className="rounded-md bg-canvas/70 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-ink-muted">
                    GPU Acceleration
                  </div>
                  <div className="mt-1 text-xs font-medium text-ink">
                    {compat.gpu_acceleration_available ? "Available" : "Disabled / Unavailable"}
                  </div>
                </div>
                <div className="rounded-md bg-canvas/70 p-2.5">
                  <div className="text-[10px] uppercase tracking-wider text-ink-muted">
                    CPU Offloading
                  </div>
                  <div className="mt-1 text-xs font-medium text-ink">
                    {compat.cpu_offloading_required ? "Likely Required" : "Not Required (small/med models)"}
                  </div>
                </div>
              </div>

              <ul className="mt-3 space-y-1 text-[11px] leading-relaxed text-ink-muted">
                {compat.notes.map((n, i) => (
                  <li key={i} className="flex items-start gap-1.5">
                    <Info className="mt-0.5 h-3 w-3 shrink-0 text-accent" aria-hidden="true" />
                    <span>{n}</span>
                  </li>
                ))}
              </ul>
            </div>

            {/* CPU + RAM + OS Grid */}
            <div className="grid gap-3 md:grid-cols-3">
              {/* CPU Card */}
              <div className="space-y-2.5 rounded-lg border border-border-subtle bg-surface p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                    <Cpu className="h-4 w-4 text-accent" aria-hidden="true" />
                    <span>Processor (CPU)</span>
                  </div>
                  <span className="font-mono text-xs text-accent">
                    {liveCpu !== null ? `${liveCpu.toFixed(1)}%` : "n/a"}
                  </span>
                </div>
                <div className="text-xs font-medium text-ink">{snap.cpu.model}</div>
                <dl className="space-y-1 text-[11px]">
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Manufacturer</dt>
                    <dd className="font-mono text-ink-secondary">{snap.cpu.manufacturer}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Physical Cores</dt>
                    <dd className="font-mono text-ink-secondary">{snap.cpu.physical_cores ?? "n/a"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Logical Processors</dt>
                    <dd className="font-mono text-ink-secondary">{snap.cpu.logical_processors ?? "n/a"}</dd>
                  </div>
                </dl>
                {liveCpu !== null && (
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-canvas">
                    <div
                      className="h-full bg-accent transition-[width] duration-300"
                      style={{ width: `${Math.min(100, Math.max(0, liveCpu))}%` }}
                    />
                  </div>
                )}
              </div>

              {/* RAM Card */}
              <div className="space-y-2.5 rounded-lg border border-border-subtle bg-surface p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                    <MemoryStick className="h-4 w-4 text-accent" aria-hidden="true" />
                    <span>Memory (RAM)</span>
                  </div>
                  <span className="font-mono text-xs text-accent">
                    {liveUsedPct !== null ? `${liveUsedPct.toFixed(1)}%` : "n/a"}
                  </span>
                </div>
                <div className="font-mono text-xs font-medium text-ink">
                  {formatGiB(snap.memory.total_bytes)} Total
                </div>
                <dl className="space-y-1 text-[11px]">
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Available</dt>
                    <dd className="font-mono text-ok">{formatGiB(liveAvailBytes)}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Used</dt>
                    <dd className="font-mono text-ink-secondary">{formatGiB(liveUsedBytes)}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Usable AI Budget</dt>
                    <dd className="font-mono text-ink-secondary">{compat.estimated_usable_ram_gb.toFixed(2)} GB</dd>
                  </div>
                </dl>
                {liveUsedPct !== null && (
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-canvas">
                    <div
                      className="h-full bg-accent transition-[width] duration-300"
                      style={{ width: `${Math.min(100, Math.max(0, liveUsedPct))}%` }}
                    />
                  </div>
                )}
              </div>

              {/* OS Card */}
              <div className="space-y-2.5 rounded-lg border border-border-subtle bg-surface p-4">
                <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                  <Monitor className="h-4 w-4 text-accent" aria-hidden="true" />
                  <span>Operating System</span>
                </div>
                <div className="text-xs font-medium text-ink">{snap.system.caption}</div>
                <dl className="space-y-1 text-[11px]">
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Version</dt>
                    <dd className="font-mono text-ink-secondary">{snap.system.version}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Build</dt>
                    <dd className="font-mono text-ink-secondary">{snap.system.build ?? "n/a"}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-ink-muted">Architecture</dt>
                    <dd className="font-mono text-ink-secondary">{snap.system.architecture}</dd>
                  </div>
                </dl>
              </div>
            </div>

            {/* GPU Selection & Cards */}
            <div className="space-y-3 rounded-lg border border-border-subtle bg-surface p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2 text-sm font-semibold text-ink">
                  <Zap className="h-4 w-4 text-accent" aria-hidden="true" />
                  <span>GPU Selection ({snap.gpus.length} detected)</span>
                </div>

                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={savingSelection}
                    onClick={() => void handleSelectGpu("auto")}
                    className={`rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                      sel.mode === "auto"
                        ? "border-accent bg-accent-soft text-accent"
                        : "border-border-subtle bg-canvas text-ink-secondary hover:text-ink"
                    }`}
                  >
                    Auto-select Best GPU
                  </button>
                  <button
                    type="button"
                    disabled={savingSelection}
                    onClick={() => void handleSelectGpu("cpu_only")}
                    className={`rounded-md border px-2.5 py-1 text-[11px] font-medium transition-colors ${
                      sel.mode === "cpu_only"
                        ? "border-accent bg-accent-soft text-accent"
                        : "border-border-subtle bg-canvas text-ink-secondary hover:text-ink"
                    }`}
                  >
                    CPU-only Mode
                  </button>
                </div>
              </div>

              {snap.gpus.length === 0 ? (
                <div className="rounded-md border border-warn/30 bg-warn/5 p-3 text-xs text-warn">
                  No physical GPU detected. CPU-only mode will be used.
                </div>
              ) : (
                <div className="grid gap-3 md:grid-cols-2">
                  {snap.gpus.map((gpu: GpuInfo) => {
                    const isSelected =
                      sel.mode === "manual"
                        ? sel.preferred_gpu_id === gpu.id
                        : sel.mode === "auto" && compat.selected_gpu_id === gpu.id;
                    return (
                      <button
                        key={gpu.id}
                        type="button"
                        disabled={savingSelection}
                        onClick={() => void handleSelectGpu("manual", gpu.id)}
                        className={`flex flex-col gap-2 rounded-lg border p-3.5 text-left transition-colors ${
                          isSelected
                            ? "border-accent bg-accent-soft/40 ring-1 ring-accent/40"
                            : "border-border-subtle bg-canvas/60 hover:border-border-strong"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="text-xs font-semibold text-ink">{gpu.name}</div>
                            <div className="text-[10px] text-ink-muted">
                              {gpu.vendor} · {gpu.is_integrated ? "Integrated" : "Discrete"}
                              {gpu.architecture ? ` · ${gpu.architecture}` : ""}
                            </div>
                          </div>
                          {isSelected && (
                            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-accent/20 px-2 py-0.5 text-[10px] font-medium text-accent">
                              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                              {sel.mode === "auto" ? "Auto Selected" : "Selected"}
                            </span>
                          )}
                        </div>

                        <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-[11px]">
                          <div>
                            <dt className="text-ink-muted">Dedicated VRAM</dt>
                            <dd className="font-mono text-ink-secondary">
                              {gpu.is_integrated
                                ? "0 GB (Shared)"
                                : formatGiB(gpu.dedicated_vram_bytes)}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-ink-muted">Shared Memory</dt>
                            <dd className="font-mono text-ink-secondary">
                              {formatGiB(gpu.shared_memory_bytes)}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-ink-muted">GPU Utilisation</dt>
                            <dd className="font-mono text-ink-secondary">
                              {gpu.gpu_utilisation_percent !== null
                                ? `${gpu.gpu_utilisation_percent.toFixed(1)}%`
                                : "Unavailable"}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-ink-muted">VRAM Utilisation</dt>
                            <dd className="font-mono text-ink-secondary">
                              {gpu.vram_utilisation_percent !== null
                                ? `${gpu.vram_utilisation_percent.toFixed(1)}%`
                                : "Unavailable"}
                            </dd>
                          </div>
                          <div>
                            <dt className="text-ink-muted">Driver</dt>
                            <dd className="font-mono text-ink-secondary">
                              {gpu.driver_version ?? "Unavailable"} ({gpu.driver_status})
                            </dd>
                          </div>
                          <div>
                            <dt className="text-ink-muted">CUDA</dt>
                            <dd className="font-mono text-ink-secondary">
                              {gpu.vendor === "NVIDIA"
                                ? gpu.cuda_available
                                  ? "Available"
                                  : "Unavailable"
                                : "N/A (Non-NVIDIA)"}
                            </dd>
                          </div>
                        </dl>

                        <div className="border-t border-border-subtle pt-1.5 text-[10px] text-ink-muted">
                          {gpu.acceleration_status}
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-ink-muted">
                <span>
                  NVML:{" "}
                  <code className="font-mono">
                    {snap.gpu_diagnostics.nvml_available ? "available" : "unavailable"}
                  </code>{" "}
                  · nvidia-smi:{" "}
                  <code className="font-mono">
                    {snap.gpu_diagnostics.nvidia_smi_available ? "available" : "not found"}
                  </code>
                </span>
                <span>
                  Persisted in SQLite: <code className="font-mono">{payload.db_path}</code>
                </span>
              </div>
            </div>

            {/* Storage Card */}
            <div className="space-y-2.5 rounded-lg border border-border-subtle bg-surface p-4">
              <div className="flex items-center gap-2 text-xs font-semibold text-ink">
                <HardDrive className="h-4 w-4 text-accent" aria-hidden="true" />
                <span>Storage Volumes</span>
              </div>
              <div className="grid gap-2.5 sm:grid-cols-2">
                {snap.storage.drives.map((d) => (
                  <div key={d.device} className="space-y-1.5 rounded-md border border-border-subtle bg-canvas/60 p-3 text-[11px]">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-ink">
                        {d.device} ({d.label})
                      </span>
                      <span className="font-mono text-[10px] text-ink-muted">{d.filesystem}</span>
                    </div>
                    <div className="flex justify-between font-mono text-[10px] text-ink-secondary">
                      <span>{formatGiB(d.free_bytes)} free</span>
                      <span>{formatGiB(d.total_bytes)} total</span>
                    </div>
                    {d.used_percent !== null && (
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface">
                        <div
                          className={`h-full ${d.used_percent > 90 ? "bg-warn" : "bg-accent"}`}
                          style={{ width: `${Math.min(100, Math.max(0, d.used_percent))}%` }}
                        />
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </>
        )}

        {/* Navigation footer */}
        <div className="flex items-center justify-between pt-2">
          <button
            type="button"
            onClick={() => onNavigate("welcome")}
            className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle bg-surface px-3.5 py-2 text-xs font-medium text-ink-secondary hover:bg-surface-hover hover:text-ink"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            Back to Welcome
          </button>
          <button
            type="button"
            onClick={() => onNavigate("models")}
            className="inline-flex items-center gap-1.5 rounded-md bg-accent px-4 py-2 text-xs font-medium text-white hover:bg-accent-hover"
          >
            Continue to Model Config
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </div>
  );
}
