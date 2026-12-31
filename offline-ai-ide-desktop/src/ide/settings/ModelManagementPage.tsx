import { useState } from "react";
import {
  CheckCircle2,
  Cpu,
  Download,
  Loader2,
  RefreshCw,
  ServerCrash,
  Star,
  Trash2,
  X,
} from "lucide-react";
import type { UseModelsResult } from "../hooks/useModels";
import { formatBytes } from "../services/models";

interface ModelManagementPageProps {
  modelsState: UseModelsResult;
  onModelChanged?: (message: string) => void;
}

export function ModelManagementPage({
  modelsState,
  onModelChanged,
}: ModelManagementPageProps) {
  const {
    provider,
    models,
    runningModels,
    suggestions,
    defaultModel,
    generation,
    isLoading,
    error,
    activeDownload,
    refresh,
    setDefault,
    downloadModel,
    cancelDownload,
    deleteModel,
  } = modelsState;

  const [customTag, setCustomTag] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const [actionBusy, setActionBusy] = useState<string | null>(null);

  const installedNames = new Set(models.map((m) => m.name));
  const codeSuggestions = suggestions.filter((s) => s.category === "code");
  const generalSuggestions = suggestions.filter((s) => s.category === "general");

  const handleSetDefault = async (name: string) => {
    setActionBusy(`default:${name}`);
    try {
      await setDefault(name);
      onModelChanged?.(`Default model switched to ${name} (saved in SQLite).`);
    } finally {
      setActionBusy(null);
    }
  };

  const handleDelete = async (name: string) => {
    setActionBusy(`delete:${name}`);
    try {
      await deleteModel(name);
      onModelChanged?.(`Removed local model ${name}.`);
      setConfirmDelete(null);
    } finally {
      setActionBusy(null);
    }
  };

  const handleDownload = async (tag: string) => {
    const clean = tag.trim();
    if (!clean) return;
    setCustomTag("");
    await downloadModel(clean);
    onModelChanged?.(`Finished download workflow for ${clean}.`);
  };

  const isDownloading = Boolean(activeDownload && !activeDownload.done);

  return (
    <div className="space-y-5">
      {/* Ollama Service Status */}
      <section className="rounded-lg border border-border-subtle bg-canvas/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span
              className={`flex h-8 w-8 items-center justify-center rounded-lg border ${
                provider?.running
                  ? "border-ok/35 bg-ok/10 text-ok"
                  : "border-err/35 bg-err/10 text-err"
              }`}
            >
              {provider?.running ? (
                <Cpu className="h-4 w-4" aria-hidden="true" />
              ) : (
                <ServerCrash className="h-4 w-4" aria-hidden="true" />
              )}
            </span>
            <div>
              <h3 className="text-sm font-semibold text-ink">
                {provider?.display_name ?? "Ollama (Local)"}
              </h3>
              <p className="font-mono text-[11px] text-ink-muted">
                {provider?.base_url ?? "http://127.0.0.1:11434"} (localhost only)
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                provider?.running
                  ? "border-ok/35 bg-ok/10 text-ok"
                  : "border-err/35 bg-err/10 text-err"
              }`}
            >
              {provider?.running
                ? `Running${provider.version ? ` v${provider.version}` : ""}`
                : provider?.installed
                  ? "Installed · Stopped"
                  : "Not Installed"}
            </span>
            <button
              type="button"
              onClick={() => void refresh()}
              className="inline-flex h-7 items-center gap-1.5 rounded-md border border-border-subtle bg-surface-elevated px-2.5 text-xs text-ink hover:border-accent/60"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              Refresh
            </button>
          </div>
        </div>

        <dl className="mt-3 grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Installed</dt>
            <dd className="mt-0.5 font-mono text-ink">
              {provider ? (provider.installed ? "Yes" : "No") : "Checking"}
            </dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Default Model</dt>
            <dd className="mt-0.5 truncate font-mono text-ink" title={defaultModel ?? "None"}>
              {defaultModel ?? "None selected"}
            </dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Loaded in RAM</dt>
            <dd className="mt-0.5 font-mono text-ink">{runningModels.length}</dd>
          </div>
          <div className="rounded border border-border-subtle bg-surface p-2">
            <dt className="text-[10px] text-ink-muted">Generation State</dt>
            <dd className="mt-0.5 font-mono text-accent capitalize">
              {generation?.status ?? "idle"}
              {generation?.last_tokens_per_sec && generation.status === "idle"
                ? ` (${generation.last_tokens_per_sec} tok/s)`
                : ""}
            </dd>
          </div>
        </dl>

        {provider?.executable_path && (
          <p className="mt-2 truncate font-mono text-[10px] text-ink-muted">
            CLI: {provider.executable_path}
          </p>
        )}

        {(error || provider?.error) && (
          <div
            role="alert"
            className="mt-3 rounded-md border border-warn/40 bg-warn/10 px-3 py-2.5 text-xs text-ink"
          >
            <p className="font-medium text-warn">{error ?? provider?.error}</p>
            {!provider?.installed && (
              <p className="mt-1.5 text-[11px] text-ink-secondary">
                Install Ollama on Windows with{" "}
                <code className="rounded bg-canvas px-1.5 py-0.5 font-mono text-ink">
                  winget install Ollama.Ollama
                </code>
                , then start it and click <strong>Refresh</strong>.
              </p>
            )}
            {provider?.installed && !provider.running && (
              <p className="mt-1.5 text-[11px] text-ink-secondary">
                Start the local service with{" "}
                <code className="rounded bg-canvas px-1.5 py-0.5 font-mono text-ink">
                  ollama serve
                </code>{" "}
                and click <strong>Refresh</strong>.
              </p>
            )}
          </div>
        )}
      </section>

      {/* Installed Models */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
            Installed Models ({models.length})
          </h3>
          <span className="text-[10px] text-ink-muted">Read live from Ollama /api/tags</span>
        </div>

        {models.length === 0 ? (
          <div className="rounded-lg border border-border-subtle bg-canvas/50 px-4 py-6 text-center text-xs text-ink-muted">
            {provider?.running
              ? "No local models are installed in Ollama yet. Download one below."
              : "Connect to a running Ollama service to list installed models."}
          </div>
        ) : (
          <div className="divide-y divide-border-subtle overflow-hidden rounded-lg border border-border-subtle bg-canvas/60">
            {models.map((model) => {
              const isDefault = defaultModel === model.name;
              const isConfirming = confirmDelete === model.name;
              return (
                <div
                  key={model.name}
                  className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-ink">{model.name}</span>
                      {isDefault && (
                        <span className="inline-flex items-center gap-1 rounded border border-accent/40 bg-accent-soft px-1.5 py-0.5 text-[10px] font-medium text-accent">
                          <Star className="h-2.5 w-2.5 fill-current" aria-hidden="true" />
                          Default
                        </span>
                      )}
                      {model.loaded && (
                        <span className="rounded border border-ok/35 bg-ok/10 px-1.5 py-0.5 text-[10px] font-medium text-ok">
                          Loaded
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex flex-wrap gap-3 font-mono text-[10.5px] text-ink-muted">
                      <span>{formatBytes(model.size_bytes)}</span>
                      {model.parameter_size && <span>{model.parameter_size}</span>}
                      {model.quantization_level && <span>{model.quantization_level}</span>}
                      {model.family && <span>{model.family}</span>}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    {!isDefault && (
                      <button
                        type="button"
                        disabled={actionBusy !== null}
                        onClick={() => void handleSetDefault(model.name)}
                        className="rounded-md border border-border-subtle bg-surface-elevated px-2.5 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent/60 disabled:opacity-50"
                      >
                        Set Default
                      </button>
                    )}

                    {isConfirming ? (
                      <>
                        <button
                          type="button"
                          disabled={actionBusy !== null}
                          onClick={() => void handleDelete(model.name)}
                          className="rounded-md bg-err px-2 py-1 text-[11px] font-medium text-canvas hover:brightness-110"
                        >
                          Confirm
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDelete(null)}
                          className="rounded-md border border-border-subtle bg-surface px-2 py-1 text-[11px] text-ink-secondary"
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        title={`Remove ${model.name}`}
                        aria-label={`Remove ${model.name}`}
                        disabled={actionBusy !== null}
                        onClick={() => setConfirmDelete(model.name)}
                        className="rounded-md border border-border-subtle bg-surface-elevated p-1.5 text-ink-muted transition-colors hover:border-err/50 hover:text-err disabled:opacity-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Active Download Progress */}
      {activeDownload && (
        <section
          aria-live="polite"
          className={`rounded-lg border p-3.5 ${
            activeDownload.error
              ? "border-err/40 bg-err/10"
              : activeDownload.done
                ? "border-ok/35 bg-ok/10"
                : "border-accent/40 bg-accent-soft/50"
          }`}
        >
          <div className="flex items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 font-medium text-ink">
              {!activeDownload.done ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin text-accent" aria-hidden="true" />
              ) : activeDownload.error ? (
                <ServerCrash className="h-3.5 w-3.5 text-err" aria-hidden="true" />
              ) : (
                <CheckCircle2 className="h-3.5 w-3.5 text-ok" aria-hidden="true" />
              )}
              <span className="font-mono">{activeDownload.model}</span>
              <span className="text-[11px] text-ink-secondary">{activeDownload.status}</span>
            </div>

            {!activeDownload.done && (
              <button
                type="button"
                onClick={cancelDownload}
                className="inline-flex items-center gap-1 rounded border border-border-strong bg-surface px-2 py-0.5 text-[10px] text-ink hover:text-err"
              >
                <X className="h-3 w-3" aria-hidden="true" />
                Cancel
              </button>
            )}
          </div>

          {activeDownload.percent !== null && (
            <div className="mt-2">
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-canvas">
                <div
                  style={{ width: `${Math.min(100, Math.max(0, activeDownload.percent))}%` }}
                  className="h-full rounded-full bg-accent transition-all duration-150"
                />
              </div>
              <div className="mt-1 flex justify-between font-mono text-[10px] text-ink-muted">
                <span>{activeDownload.percent.toFixed(1)}%</span>
                {activeDownload.completed !== null && activeDownload.total !== null && (
                  <span>
                    {formatBytes(activeDownload.completed)} / {formatBytes(activeDownload.total)}
                  </span>
                )}
              </div>
            </div>
          )}

          {activeDownload.error && (
            <p className="mt-1.5 text-[11px] text-err">{activeDownload.error}</p>
          )}
        </section>
      )}

      {/* Custom Download Input */}
      <section className="space-y-2">
        <h3 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
          Download Model by Tag
        </h3>
        <div className="flex gap-2">
          <input
            type="text"
            value={customTag}
            onChange={(event) => setCustomTag(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && customTag.trim() && provider?.running && !isDownloading) {
                void handleDownload(customTag);
              }
            }}
            placeholder="e.g. qwen2.5-coder:1.5b or llama3.2:3b"
            className="flex-1 rounded-md border border-border-subtle bg-canvas px-3 py-1.5 font-mono text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
          <button
            type="button"
            disabled={!customTag.trim() || !provider?.running || isDownloading}
            onClick={() => void handleDownload(customTag)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-canvas transition-colors hover:bg-accent-hover disabled:cursor-not-allowed disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            Download
          </button>
        </div>
      </section>

      {/* Suggested Catalog (clearly separate from installed models) */}
      <section className="space-y-3">
        <div>
          <h3 className="text-xs font-semibold tracking-wider text-ink-muted uppercase">
            Suggested Models (Available to Download)
          </h3>
          <p className="mt-0.5 text-[11px] text-ink-muted">
            Curated tags for coding and general tasks. Not installed until downloaded via Ollama.
          </p>
        </div>

        <div className="space-y-2">
          <div className="text-[11px] font-semibold text-ink-secondary">
            Coding Models (Qwen Coder &amp; Code-Oriented)
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {codeSuggestions.map((item) => {
              const installed = installedNames.has(item.name);
              return (
                <div
                  key={item.name}
                  className="flex flex-col justify-between rounded-lg border border-border-subtle bg-canvas/60 p-3"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-ink">{item.name}</span>
                      <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                        {item.approx_size}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] leading-snug text-ink-muted">
                      {item.description}
                    </p>
                  </div>

                  <div className="mt-2.5 flex items-center justify-between gap-2">
                    <span className="text-[10px] text-ink-muted">
                      {item.recommended_for_cpu ? "16 GB RAM friendly" : "Higher RAM / slower on CPU"}
                    </span>
                    {installed ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-ok">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Installed
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={!provider?.running || isDownloading}
                        onClick={() => void handleDownload(item.name)}
                        className="inline-flex items-center gap-1 rounded border border-border-subtle bg-surface-elevated px-2 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent/60 disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <Download className="h-3 w-3" aria-hidden="true" />
                        Pull
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-2 pt-1">
          <div className="text-[11px] font-semibold text-ink-secondary">
            General-Purpose Instruction Models
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {generalSuggestions.map((item) => {
              const installed = installedNames.has(item.name);
              return (
                <div
                  key={item.name}
                  className="flex flex-col justify-between rounded-lg border border-border-subtle bg-canvas/60 p-3"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-mono text-xs font-semibold text-ink">{item.name}</span>
                      <span className="shrink-0 font-mono text-[10px] text-ink-muted">
                        {item.approx_size}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] leading-snug text-ink-muted">
                      {item.description}
                    </p>
                  </div>

                  <div className="mt-2.5 flex items-center justify-between gap-2">
                    <span className="text-[10px] text-ink-muted">
                      {item.recommended_for_cpu ? "16 GB RAM friendly" : "Higher RAM / slower on CPU"}
                    </span>
                    {installed ? (
                      <span className="inline-flex items-center gap-1 text-[11px] font-medium text-ok">
                        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        Installed
                      </span>
                    ) : (
                      <button
                        type="button"
                        disabled={!provider?.running || isDownloading}
                        onClick={() => void handleDownload(item.name)}
                        className="inline-flex items-center gap-1 rounded border border-border-subtle bg-surface-elevated px-2 py-1 text-[11px] font-medium text-ink transition-colors hover:border-accent/60 disabled:cursor-not-allowed disabled:opacity-40"
                      >
                        <Download className="h-3 w-3" aria-hidden="true" />
                        Pull
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
