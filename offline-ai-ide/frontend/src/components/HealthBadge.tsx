import { RefreshCw } from "lucide-react";
import type { HealthState } from "../hooks/useBackendHealth";

interface HealthBadgeProps {
  state: HealthState;
  isRefreshing: boolean;
  onRefresh: () => void;
}

const STATE_CONFIG: Record<HealthState, { label: string; dotClass: string; badgeClass: string }> = {
  checking: {
    label: "API…",
    dotClass: "bg-ink-muted",
    badgeClass: "border-border-subtle bg-surface-elevated text-ink-muted",
  },
  online: {
    label: "API Online",
    dotClass: "bg-ok",
    badgeClass: "border-ok/30 bg-ok/10 text-ok",
  },
  degraded: {
    label: "API Degraded",
    dotClass: "bg-warn",
    badgeClass: "border-warn/30 bg-warn/10 text-warn",
  },
  offline: {
    label: "API Offline",
    dotClass: "bg-err",
    badgeClass: "border-err/30 bg-err/10 text-err",
  },
};

export function HealthBadge({ state, isRefreshing, onRefresh }: HealthBadgeProps) {
  const config = STATE_CONFIG[state];

  return (
    <button
      type="button"
      onClick={onRefresh}
      aria-live="polite"
      title="Backend health status (/api/health) — click to refresh"
      className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2 text-[11px] font-medium whitespace-nowrap transition-colors hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${config.badgeClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${config.dotClass}`} aria-hidden="true" />
      <span className="hidden sm:inline">{config.label}</span>
      <RefreshCw
        className={`h-3 w-3 opacity-80 ${isRefreshing ? "animate-spin" : ""}`}
        aria-hidden="true"
      />
    </button>
  );
}
