import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchModelCatalog,
  fetchModels,
  pullModelStream,
  removeModel,
  saveDefaultModel,
  type GenerationState,
  type InstalledModel,
  type ProviderStatus,
  type PullProgressEvent,
  type RunningModel,
  type SuggestedModel,
} from "../services/models";

export interface ActiveDownload {
  model: string;
  status: string;
  percent: number | null;
  completed: number | null;
  total: number | null;
  done: boolean;
  error: string | null;
}

export interface UseModelsResult {
  provider: ProviderStatus | null;
  models: InstalledModel[];
  runningModels: RunningModel[];
  suggestions: SuggestedModel[];
  defaultModel: string | null;
  generation: GenerationState | null;
  isLoading: boolean;
  error: string | null;
  activeDownload: ActiveDownload | null;
  refresh: () => Promise<void>;
  setDefault: (model: string | null) => Promise<void>;
  downloadModel: (name: string) => Promise<void>;
  cancelDownload: () => void;
  deleteModel: (name: string) => Promise<void>;
  setLocalGeneration: (status: GenerationState["status"], model?: string | null, extra?: Partial<GenerationState>) => void;
}

export function useModels(): UseModelsResult {
  const [provider, setProvider] = useState<ProviderStatus | null>(null);
  const [models, setModels] = useState<InstalledModel[]>([]);
  const [runningModels, setRunningModels] = useState<RunningModel[]>([]);
  const [suggestions, setSuggestions] = useState<SuggestedModel[]>([]);
  const [defaultModel, setDefaultModel] = useState<string | null>(null);
  const [generation, setGeneration] = useState<GenerationState | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [activeDownload, setActiveDownload] = useState<ActiveDownload | null>(null);

  const pullAbortRef = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    setIsLoading(true);
    try {
      const data = await fetchModels();
      setProvider(data.provider);
      setModels(data.models ?? []);
      setRunningModels(data.running_models ?? []);
      setDefaultModel(data.default_model ?? null);
      setGeneration(data.generation ?? null);
      setError(data.error ?? data.provider.error ?? null);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to reach the FastAPI backend (/api/models).",
      );
      setProvider(null);
      setModels([]);
      setRunningModels([]);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    void fetchModelCatalog()
      .then(setSuggestions)
      .catch(() => setSuggestions([]));

    const timer = window.setInterval(() => {
      void refresh();
    }, 10_000);
    return () => {
      window.clearInterval(timer);
      pullAbortRef.current?.abort();
    };
  }, [refresh]);

  const setDefault = useCallback(async (model: string | null) => {
    setError(null);
    try {
      const result = await saveDefaultModel(model);
      setDefaultModel(result.default_model);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save default model.";
      setError(msg);
      throw err;
    }
  }, []);

  const downloadModel = useCallback(
    async (name: string) => {
      const trimmed = name.trim();
      if (!trimmed) return;
      pullAbortRef.current?.abort();
      const controller = new AbortController();
      pullAbortRef.current = controller;

      setError(null);
      setActiveDownload({
        model: trimmed,
        status: "starting download…",
        percent: null,
        completed: null,
        total: null,
        done: false,
        error: null,
      });

      const handleEvent = (ev: PullProgressEvent) => {
        setActiveDownload({
          model: trimmed,
          status: ev.status,
          percent: ev.percent ?? null,
          completed: ev.completed ?? null,
          total: ev.total ?? null,
          done: ev.done,
          error: ev.error ?? null,
        });
      };

      try {
        await pullModelStream(trimmed, handleEvent, controller.signal);
        await refresh();
      } catch (err) {
        if (controller.signal.aborted) {
          setActiveDownload((prev) =>
            prev ? { ...prev, status: "cancelled", done: true, error: "Download cancelled." } : null,
          );
          return;
        }
        const msg = err instanceof Error ? err.message : "Download failed.";
        setActiveDownload((prev) =>
          prev ? { ...prev, status: "error", done: true, error: msg } : null,
        );
        setError(msg);
      }
    },
    [refresh],
  );

  const cancelDownload = useCallback(() => {
    pullAbortRef.current?.abort();
  }, []);

  const deleteModel = useCallback(
    async (name: string) => {
      setError(null);
      try {
        const res = await removeModel(name);
        setDefaultModel(res.default_model);
        await refresh();
      } catch (err) {
        const msg = err instanceof Error ? err.message : `Failed to remove ${name}.`;
        setError(msg);
        throw err;
      }
    },
    [refresh],
  );

  const setLocalGeneration = useCallback(
    (
      status: GenerationState["status"],
      model?: string | null,
      extra?: Partial<GenerationState>,
    ) => {
      setGeneration((prev) => ({
        status,
        model: model !== undefined ? model : prev?.model ?? null,
        provider: prev?.provider ?? "ollama",
        last_error: extra?.last_error ?? (status === "error" ? prev?.last_error ?? null : null),
        last_tokens_per_sec: extra?.last_tokens_per_sec ?? prev?.last_tokens_per_sec ?? null,
        last_duration_ms: extra?.last_duration_ms ?? prev?.last_duration_ms ?? null,
        updated_at: new Date().toISOString(),
      }));
    },
    [],
  );

  return {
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
    setLocalGeneration,
  };
}
