import { useEffect, useRef, useState } from "react";
import {
  Bot,
  ChevronDown,
  Columns2,
  Cpu,
  FolderOpen,
  FolderPlus,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Search,
  Settings,
  Sparkles,
} from "lucide-react";
import type { HealthState } from "../hooks/useBackendHealth";
import type { UseModelsResult } from "../hooks/useModels";
import { useIDE } from "../state/IDEContext";
import { AGENT_MODES } from "../types/ide";
import { HealthBadge } from "./HealthBadge";

interface TopBarProps {
  healthState: HealthState;
  isHealthRefreshing: boolean;
  onRefreshHealth: () => void;
  modelsState: UseModelsResult;
}

export function TopBar({
  healthState,
  isHealthRefreshing,
  onRefreshHealth,
  modelsState,
}: TopBarProps) {
  const { state, activeProject, dispatch, openDiskFolder } = useIDE();
  const [projectMenuOpen, setProjectMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!projectMenuOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setProjectMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", onPointerDown);
    return () => window.removeEventListener("mousedown", onPointerDown);
  }, [projectMenuOpen]);

  return (
    <header className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-border-subtle bg-surface px-3">
      {/* Left: Brand + Project Switcher */}
      <div className="flex min-w-0 items-center gap-2">
        <div className="flex shrink-0 items-center gap-2 pr-1">
          <span className="flex h-6 w-6 items-center justify-center rounded-md bg-accent/15 text-accent ring-1 ring-accent/30">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
          </span>
          <span className="hidden text-xs font-semibold tracking-tight text-ink md:inline">
            Offline AI IDE
          </span>
        </div>

        <span className="hidden h-4 w-px bg-border-subtle md:block" aria-hidden="true" />

        <div ref={menuRef} className="relative">
          <button
            type="button"
            onClick={() => setProjectMenuOpen((v) => !v)}
            aria-expanded={projectMenuOpen}
            aria-haspopup="menu"
            className="inline-flex h-7 max-w-[180px] items-center gap-1.5 rounded-md border border-border-subtle bg-surface-elevated px-2 text-xs text-ink transition-colors hover:border-border-strong hover:bg-surface-hover focus-visible:outline-2 focus-visible:outline-accent"
          >
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
            <span className="truncate font-medium">{activeProject.name}</span>
            <ChevronDown className="h-3 w-3 shrink-0 text-ink-muted" aria-hidden="true" />
          </button>

          {projectMenuOpen && (
            <div
              role="menu"
              className="animate-ide-in absolute top-8 left-0 z-40 w-64 rounded-lg border border-border-strong bg-surface p-1.5 shadow-2xl"
            >
              <div className="px-2 py-1 text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
                Projects
              </div>
              {state.projects.map((proj) => {
                const isActive = proj.id === activeProject.id;
                return (
                  <button
                    key={proj.id}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      dispatch({ type: "SWITCH_PROJECT", projectId: proj.id });
                      setProjectMenuOpen(false);
                    }}
                    className={`flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-xs transition-colors ${
                      isActive
                        ? "bg-accent-soft text-ink"
                        : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
                    }`}
                  >
                    <span className="truncate font-medium">{proj.name}</span>
                    <span className="ml-2 shrink-0 text-[10px] text-ink-muted">
                      {proj.source === "local-workspace" ? "Local" : "Disk"}
                    </span>
                  </button>
                );
              })}

              <div className="my-1.5 border-t border-border-subtle" />

              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setProjectMenuOpen(false);
                  void openDiskFolder();
                }}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs text-ink-secondary transition-colors hover:bg-surface-hover hover:text-ink"
              >
                <FolderOpen className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                <span>Open Local Folder…</span>
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setProjectMenuOpen(false);
                  dispatch({ type: "SET_NEW_PROJECT_OPEN", open: true });
                }}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs text-ink-secondary transition-colors hover:bg-surface-hover hover:text-ink"
              >
                <FolderPlus className="h-3.5 w-3.5 text-ok" aria-hidden="true" />
                <span>New Workspace Project…</span>
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Center: Command Palette trigger */}
      <button
        type="button"
        onClick={() => dispatch({ type: "SET_PALETTE", mode: "commands" })}
        title="Open Command Palette (Ctrl+K or Ctrl+Shift+P)"
        className="hidden h-7 w-full max-w-xs items-center justify-between gap-2 rounded-md border border-border-subtle bg-canvas/80 px-2.5 text-xs text-ink-muted transition-colors hover:border-border-strong hover:text-ink-secondary focus-visible:outline-2 focus-visible:outline-accent lg:flex"
      >
        <span className="flex items-center gap-2 truncate">
          <Search className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate">Search files or run command…</span>
        </span>
        <kbd className="rounded border border-border-subtle bg-surface-elevated px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
          Ctrl+K
        </kbd>
      </button>

      {/* Right: Model selector (live from Ollama), Agent Mode, Layout Toggles, Health, Settings */}
      <div className="flex shrink-0 items-center gap-1.5">
        <div
          title={
            modelsState.provider?.running
              ? `Ollama running (${modelsState.models.length} installed)`
              : "Ollama offline — click to manage models"
          }
          className="hidden h-7 items-center gap-1.5 rounded-md border border-border-subtle bg-surface-elevated px-2 text-xs text-ink-muted xl:flex"
        >
          <span
            className={`h-1.5 w-1.5 shrink-0 rounded-full ${
              modelsState.generation?.status === "generating" ||
              modelsState.generation?.status === "loading"
                ? "animate-pulse bg-accent"
                : modelsState.provider?.running
                  ? "bg-ok"
                  : "bg-err"
            }`}
            aria-hidden="true"
          />
          <Cpu className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
          <select
            aria-label="Default Ollama model"
            value={modelsState.defaultModel ?? ""}
            onChange={(event) => {
              const val = event.target.value;
              if (val === "__manage__") {
                dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" });
                return;
              }
              void modelsState.setDefault(val || null).then(() => {
                dispatch({
                  type: "ADD_LOG",
                  level: "info",
                  source: "models",
                  message: val
                    ? `Switched default model to ${val}.`
                    : "Cleared default model.",
                });
              });
            }}
            className="max-w-[160px] bg-transparent font-mono text-[11px] font-medium text-ink focus:outline-none"
          >
            <option value="" className="bg-surface text-ink-muted">
              {modelsState.provider?.running
                ? modelsState.models.length > 0
                  ? "Select model…"
                  : "No models installed"
                : "Ollama offline"}
            </option>
            {modelsState.models.map((m) => (
              <option key={m.name} value={m.name} className="bg-surface text-ink">
                {m.name}
              </option>
            ))}
            <option value="__manage__" className="bg-surface text-accent">
              Manage Models…
            </option>
          </select>
        </div>

        <label
          title="Agent mode selector"
          className="hidden h-7 items-center gap-1 rounded-md border border-border-subtle bg-surface-elevated px-2 text-xs text-ink-muted sm:flex"
        >
          <Bot className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
          <select
            aria-label="Agent mode"
            value={state.agentMode}
            onChange={(event) =>
              dispatch({
                type: "SET_AGENT_MODE",
                mode: event.target.value as typeof state.agentMode,
              })
            }
            className="bg-transparent text-[11px] font-medium text-ink focus:outline-none"
          >
            {AGENT_MODES.map((mode) => (
              <option key={mode.id} value={mode.id} className="bg-surface text-ink">
                {mode.label}
              </option>
            ))}
          </select>
        </label>

        <div className="flex items-center rounded-md border border-border-subtle bg-canvas/50 p-0.5">
          <button
            type="button"
            onClick={() => dispatch({ type: "SET_PALETTE", mode: "commands" })}
            title="Command Palette (Ctrl+K)"
            aria-label="Command Palette"
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink lg:hidden"
          >
            <Search className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() =>
              dispatch({ type: "UPDATE_LAYOUT", patch: { leftOpen: !state.layout.leftOpen } })
            }
            aria-pressed={state.layout.leftOpen}
            title="Toggle Left Sidebar (Ctrl+B)"
            aria-label="Toggle Left Sidebar"
            className={`rounded p-1 transition-colors ${
              state.layout.leftOpen
                ? "bg-surface-elevated text-ink"
                : "text-ink-muted hover:bg-surface-hover hover:text-ink"
            }`}
          >
            <PanelLeft className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() =>
              dispatch({ type: "UPDATE_LAYOUT", patch: { bottomOpen: !state.layout.bottomOpen } })
            }
            aria-pressed={state.layout.bottomOpen}
            title="Toggle Bottom Panel (Ctrl+J)"
            aria-label="Toggle Bottom Panel"
            className={`rounded p-1 transition-colors ${
              state.layout.bottomOpen
                ? "bg-surface-elevated text-ink"
                : "text-ink-muted hover:bg-surface-hover hover:text-ink"
            }`}
          >
            <PanelBottom className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => dispatch({ type: "TOGGLE_SPLIT" })}
            aria-pressed={state.layout.splitOpen}
            title="Toggle Split Editor (Ctrl+\)"
            aria-label="Toggle Split Editor"
            className={`hidden rounded p-1 transition-colors md:inline-flex ${
              state.layout.splitOpen
                ? "bg-surface-elevated text-accent"
                : "text-ink-muted hover:bg-surface-hover hover:text-ink"
            }`}
          >
            <Columns2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() =>
              dispatch({ type: "UPDATE_LAYOUT", patch: { rightOpen: !state.layout.rightOpen } })
            }
            aria-pressed={state.layout.rightOpen}
            title="Toggle AI Sidebar (Ctrl+L)"
            aria-label="Toggle AI Sidebar"
            className={`rounded p-1 transition-colors ${
              state.layout.rightOpen
                ? "bg-surface-elevated text-ink"
                : "text-ink-muted hover:bg-surface-hover hover:text-ink"
            }`}
          >
            <PanelRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <HealthBadge
          state={healthState}
          isRefreshing={isHealthRefreshing}
          onRefresh={onRefreshHealth}
        />

        <button
          type="button"
          onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true })}
          title="Settings & Diagnostics (Ctrl+,)"
          aria-label="Open Settings"
          className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-border-subtle bg-surface-elevated text-ink-muted transition-colors hover:border-border-strong hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
        >
          <Settings className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </header>
  );
}
