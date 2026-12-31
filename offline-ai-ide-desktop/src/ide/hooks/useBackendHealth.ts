import { useCallback, useEffect, useRef, useState } from "react";
import { type BackendHealth, checkBackendHealth } from "../services/health";

export type HealthState = "checking" | "online" | "degraded" | "offline";

export interface UseBackendHealthResult {
  state: HealthState;
  data: BackendHealth | null;
  error: string | null;
  lastCheckedAt: Date | null;
  isRefreshing: boolean;
  refresh: () => Promise<void>;
}

const DEFAULT_POLL_INTERVAL_MS = 5000;

function getPollIntervalMs(): number {
  const raw = import.meta.env.VITE_HEALTH_POLL_INTERVAL_MS;
  const parsed = Number(raw);
  return Number.isFinite(parsed) && parsed >= 1000 ? parsed : DEFAULT_POLL_INTERVAL_MS;
}

export function useBackendHealth(): UseBackendHealthResult {
  const [state, setState] = useState<HealthState>("checking");
  const [data, setData] = useState<BackendHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastCheckedAt, setLastCheckedAt] = useState<Date | null>(null);
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const activeControllerRef = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    activeControllerRef.current?.abort();
    const controller = new AbortController();
    activeControllerRef.current = controller;
    setIsRefreshing(true);

    try {
      const health = await checkBackendHealth(controller.signal);
      if (controller.signal.aborted) return;
      setData(health);
      setError(health.database.error ?? null);
      setState(health.status === "ok" ? "online" : "degraded");
      setLastCheckedAt(new Date());
    } catch (err) {
      if (controller.signal.aborted) return;
      const message = err instanceof Error ? err.message : "Unable to reach backend.";
      setData(null);
      setError(message);
      setState("offline");
      setLastCheckedAt(new Date());
    } finally {
      if (!controller.signal.aborted) {
        setIsRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void refresh();
    const intervalId = window.setInterval(() => {
      void refresh();
    }, getPollIntervalMs());

    return () => {
      window.clearInterval(intervalId);
      activeControllerRef.current?.abort();
    };
  }, [refresh]);

  return {
    state,
    data,
    error,
    lastCheckedAt,
    isRefreshing,
    refresh,
  };
}
