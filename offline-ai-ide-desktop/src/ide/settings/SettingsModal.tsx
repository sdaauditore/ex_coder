import { RefreshCw } from "lucide-react";
import type { HealthState } from "../hooks/useBackendHealth";
import type { UseModelsResult } from "../hooks/useModels";
import { getApiBaseUrl } from "../services/api";
import type { BackendHealth } from "../services/health";
import { useIDE } from "../state/IDEContext";
import type { SettingsTab } from "../types/ide";
import { Modal } from "../components/Modal";
import { MemoryPanel } from "./MemoryPanel";
import { ModelManagementPage } from "./ModelManagementPage";
import { SecurityPanel } from "./SecurityPanel";

interface SettingsModalProps {
  healthState: HealthState;
  healthData: BackendHealth | null;
  healthError: string | null;
  lastCheckedAt: Date | null;
  isRefreshing: boolean;
  onRefreshHealth: () => void;
  modelsState: UseModelsResult;
}

const SHORTCUTS: Array<{ keys: string; action: string }> = [
  { keys: "Ctrl+K / Ctrl+Shift+P", action: "Open Command Palette" },
  { keys: "Ctrl+P", action: "Quick Open File" },
  { keys: "Ctrl+S", action: "Save Active File" },
  { keys: "Ctrl+\\", action: "Toggle Split Editor" },
  { keys: "Ctrl+B", action: "Toggle Left Sidebar" },
  { keys: "Ctrl+J", action: "Toggle Bottom Panel" },
  { keys: "Ctrl+L", action: "Toggle AI Sidebar" },
  { keys: "Ctrl+Shift+F", action: "Focus Project Search" },
  { keys: "Ctrl+Shift+G", action: "Focus Git Changes" },
  { keys: "Alt+W", action: "Close Active Tab" },
  { keys: "Ctrl+,", action: "Open Settings & Diagnostics" },
  { keys: "Esc", action: "Close Active Modal or Palette" },
];

export function SettingsModal({
  healthState,
  healthData,
  healthError,
  lastCheckedAt,
  isRefreshing,
  onRefreshHealth,
  modelsState,
}: SettingsModalProps) {
  const { state, dispatch } = useIDE();
  const tab = state.settingsTab;

  const apiBase = getApiBaseUrl() || "Vite dev proxy (/api -> http://127.0.0.1:8000)";

  return (
    <Modal
      open={state.settingsOpen}
      title="Settings & Model Management"
      subtitle="Manage local Ollama models, editor preferences, shortcuts, and backend diagnostics."
      maxWidthClass="max-w-3xl"
      onClose={() => dispatch({ type: "SET_SETTINGS_OPEN", open: false })}
    >
      <div className="flex border-b border-border-subtle px-5">
        {(
          [
            { id: "models" as SettingsTab, label: "Models (Ollama)" },
            { id: "memory" as SettingsTab, label: "Index & Memory" },
            { id: "security" as SettingsTab, label: "Security & Backups" },
            { id: "editor" as SettingsTab, label: "Editor & Layout" },
            { id: "shortcuts" as SettingsTab, label: "Keyboard Shortcuts" },
            { id: "backend" as SettingsTab, label: "Backend & SQLite" },
          ] as const
        ).map((item) => (
          <button
            key={item.id}
            type="button"
            onClick={() => dispatch({ type: "SET_SETTINGS_TAB", tab: item.id })}
            className={`relative px-3 py-2.5 text-xs font-medium transition-colors ${
              tab === item.id
                ? "text-ink before:absolute before:inset-x-0 before:bottom-0 before:h-[2px] before:bg-accent"
                : "text-ink-muted hover:text-ink-secondary"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="p-5">
        {tab === "models" && (
          <ModelManagementPage
            modelsState={modelsState}
            onModelChanged={(message) =>
              dispatch({ type: "ADD_LOG", level: "info", source: "models", message })
            }
          />
        )}

        {tab === "memory" && <MemoryPanel />}

        {tab === "security" && <SecurityPanel />}

        {tab === "editor" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-4 border-b border-border-subtle pb-3">
              <div>
                <div className="text-xs font-medium text-ink">Font Size</div>
                <div className="text-[11px] text-ink-muted">Monaco editor font size in pixels</div>
              </div>
              <input
                type="number"
                min={10}
                max={24}
                value={state.editorPrefs.fontSize}
                onChange={(event) => {
                  const val = Math.min(24, Math.max(10, Number(event.target.value) || 13));
                  dispatch({ type: "UPDATE_PREFS", patch: { fontSize: val } });
                }}
                className="w-20 rounded border border-border-subtle bg-canvas px-2 py-1 text-right font-mono text-xs text-ink focus:border-accent focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-between gap-4 border-b border-border-subtle pb-3">
              <div>
                <div className="text-xs font-medium text-ink">Tab Size</div>
                <div className="text-[11px] text-ink-muted">Spaces per indentation level</div>
              </div>
              <select
                value={state.editorPrefs.tabSize}
                onChange={(event) =>
                  dispatch({ type: "UPDATE_PREFS", patch: { tabSize: Number(event.target.value) } })
                }
                className="rounded border border-border-subtle bg-canvas px-2 py-1 text-xs text-ink focus:border-accent focus:outline-none"
              >
                <option value={2}>2 spaces</option>
                <option value={4}>4 spaces</option>
                <option value={8}>8 spaces</option>
              </select>
            </div>

            <div className="flex items-center justify-between gap-4 border-b border-border-subtle pb-3">
              <div>
                <div className="text-xs font-medium text-ink">Word Wrap</div>
                <div className="text-[11px] text-ink-muted">Wrap long lines in Monaco Editor</div>
              </div>
              <button
                type="button"
                aria-pressed={state.editorPrefs.wordWrap === "on"}
                onClick={() =>
                  dispatch({
                    type: "UPDATE_PREFS",
                    patch: { wordWrap: state.editorPrefs.wordWrap === "on" ? "off" : "on" },
                  })
                }
                className={`rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                  state.editorPrefs.wordWrap === "on"
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-border-subtle bg-surface-elevated text-ink-secondary"
                }`}
              >
                {state.editorPrefs.wordWrap === "on" ? "On" : "Off"}
              </button>
            </div>

            <div className="flex items-center justify-between gap-4 border-b border-border-subtle pb-3">
              <div>
                <div className="text-xs font-medium text-ink">Minimap</div>
                <div className="text-[11px] text-ink-muted">Show code overview minimap</div>
              </div>
              <button
                type="button"
                aria-pressed={state.editorPrefs.minimap}
                onClick={() =>
                  dispatch({ type: "UPDATE_PREFS", patch: { minimap: !state.editorPrefs.minimap } })
                }
                className={`rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                  state.editorPrefs.minimap
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-border-subtle bg-surface-elevated text-ink-secondary"
                }`}
              >
                {state.editorPrefs.minimap ? "Enabled" : "Disabled"}
              </button>
            </div>

            <div className="flex items-center justify-between gap-4">
              <div>
                <div className="text-xs font-medium text-ink">Line Numbers</div>
                <div className="text-[11px] text-ink-muted">Toggle gutter line numbers</div>
              </div>
              <button
                type="button"
                aria-pressed={state.editorPrefs.lineNumbers === "on"}
                onClick={() =>
                  dispatch({
                    type: "UPDATE_PREFS",
                    patch: { lineNumbers: state.editorPrefs.lineNumbers === "on" ? "off" : "on" },
                  })
                }
                className={`rounded-md border px-3 py-1 text-xs font-medium transition-colors ${
                  state.editorPrefs.lineNumbers === "on"
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-border-subtle bg-surface-elevated text-ink-secondary"
                }`}
              >
                {state.editorPrefs.lineNumbers === "on" ? "Visible" : "Hidden"}
              </button>
            </div>
          </div>
        )}

        {tab === "shortcuts" && (
          <div className="divide-y divide-border-subtle rounded-lg border border-border-subtle bg-canvas/60">
            {SHORTCUTS.map((item) => (
              <div key={item.keys} className="flex items-center justify-between px-3.5 py-2.5 text-xs">
                <span className="text-ink-secondary">{item.action}</span>
                <kbd className="rounded border border-border-subtle bg-surface px-2 py-0.5 font-mono text-[11px] text-ink">
                  {item.keys}
                </kbd>
              </div>
            ))}
          </div>
        )}

        {tab === "backend" && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-ink">
                Live diagnostics from <code className="font-mono">/api/health</code>
              </span>
              <button
                type="button"
                onClick={onRefreshHealth}
                className="inline-flex items-center gap-1.5 rounded-md border border-border-subtle bg-surface-elevated px-2.5 py-1 text-xs text-ink hover:border-accent/60"
              >
                <RefreshCw
                  className={`h-3 w-3 ${isRefreshing ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
                Refresh
              </button>
            </div>

            {healthError && (
              <div className="rounded-md border border-err/40 bg-err/10 px-3 py-2 text-xs text-err">
                {healthError}
              </div>
            )}

            <dl className="divide-y divide-border-subtle rounded-lg border border-border-subtle bg-canvas/60 text-xs">
              <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                <dt className="text-ink-muted">Status</dt>
                <dd className="font-mono text-ink">{healthState}</dd>
              </div>
              <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                <dt className="text-ink-muted">API Endpoint</dt>
                <dd className="break-all font-mono text-ink">{apiBase}</dd>
              </div>
              <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                <dt className="text-ink-muted">Last Checked</dt>
                <dd className="font-mono text-ink">
                  {lastCheckedAt ? lastCheckedAt.toISOString() : "Never"}
                </dd>
              </div>
              {healthData && (
                <>
                  <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                    <dt className="text-ink-muted">Offline Mode</dt>
                    <dd className="font-mono text-ink">{String(healthData.offline_mode)}</dd>
                  </div>
                  <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                    <dt className="text-ink-muted">SQLite</dt>
                    <dd className="font-mono text-ink">
                      {healthData.database.status} (v{healthData.database.sqlite_version ?? "?"}, schema{" "}
                      {healthData.database.schema_version ?? "?"})
                    </dd>
                  </div>
                  <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                    <dt className="text-ink-muted">Database Path</dt>
                    <dd className="break-all font-mono text-ink">{healthData.database.path}</dd>
                  </div>
                  <div className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                    <dt className="text-ink-muted">Python Runtime</dt>
                    <dd className="font-mono text-ink">{healthData.runtime.python_version}</dd>
                  </div>
                  {Object.entries(healthData.modules).map(([mod, status]) => (
                    <div key={mod} className="grid grid-cols-[160px_1fr] px-3.5 py-2">
                      <dt className="font-mono text-ink-muted">{mod}</dt>
                      <dd
                        className={`font-mono ${
                          status === "ready" ? "text-ok" : "text-ink-secondary"
                        }`}
                      >
                        {status}
                      </dd>
                    </div>
                  ))}
                </>
              )}
            </dl>
          </div>
        )}
      </div>
    </Modal>
  );
}
