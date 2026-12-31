import { CheckCircle2, Database, RotateCcw } from "lucide-react";
import type { AppConfig, AppInfo } from "../types/app";

interface SettingsScreenProps {
  config: AppConfig;
  appInfo: AppInfo | null;
  onCompleteSetup: () => void;
  onResetSetup: () => void;
}

export function SettingsScreen({
  config,
  appInfo,
  onCompleteSetup,
  onResetSetup,
}: SettingsScreenProps) {
  return (
    <div className="flex h-full flex-col overflow-y-auto p-8">
      <div className="mx-auto w-full max-w-3xl space-y-6">
        <div className="space-y-1.5">
          <div className="text-[11px] font-medium uppercase tracking-wider text-accent">
            Configuration · Placeholder
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">Settings</h1>
          <p className="text-sm text-ink-secondary">
            Live configuration stored persistently across restarts. Full preferences will be added in later stages.
          </p>
        </div>

        <div className="rounded-lg border border-border-subtle bg-surface">
          <div className="flex items-center gap-2 border-b border-border-subtle px-4 py-3 text-xs font-semibold text-ink">
            <Database className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            <span>Persistent Application Configuration</span>
          </div>

          <dl className="divide-y divide-border-subtle text-xs">
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Application</dt>
              <dd className="font-mono text-ink">
                {appInfo?.name ?? "Offline AI IDE"} v{appInfo?.version ?? "0.1.0"}
              </dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Storage Engine</dt>
              <dd className="font-mono text-ink">{appInfo?.storageEngine ?? "Loading…"}</dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Database Path</dt>
              <dd className="break-all font-mono text-ink-secondary">{config.dbPath}</dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">First Launch Completed</dt>
              <dd className={`font-mono ${config.firstLaunchCompleted ? "text-ok" : "text-warn"}`}>
                {String(config.firstLaunchCompleted)}
              </dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Launch Count</dt>
              <dd className="font-mono text-ink">{config.launchCount}</dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Saved Window Size</dt>
              <dd className="font-mono text-ink">
                {config.windowWidth} × {config.windowHeight}
              </dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Last Screen</dt>
              <dd className="font-mono text-ink">{config.lastScreen}</dd>
            </div>
            <div className="grid grid-cols-[200px_1fr] px-4 py-2.5">
              <dt className="text-ink-muted">Sidebar Collapsed</dt>
              <dd className="font-mono text-ink">{String(config.sidebarCollapsed)}</dd>
            </div>
          </dl>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface p-4">
          <div className="text-xs text-ink-secondary">
            Toggle first-launch state to test onboarding behavior on the next restart.
          </div>
          <div className="flex items-center gap-2">
            {!config.firstLaunchCompleted ? (
              <button
                type="button"
                onClick={onCompleteSetup}
                className="inline-flex items-center gap-1.5 rounded-md bg-accent px-3.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover"
              >
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                Mark Setup Completed
              </button>
            ) : (
              <button
                type="button"
                onClick={onResetSetup}
                className="inline-flex items-center gap-1.5 rounded-md border border-border-strong bg-surface-elevated px-3.5 py-1.5 text-xs font-medium text-ink hover:bg-surface-hover"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Reset First-Launch Setup
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
