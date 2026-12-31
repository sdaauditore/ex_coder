import { useEffect, useMemo, useRef, useState } from "react";
import {
  Bot,
  Columns2,
  FileCode2,
  FolderOpen,
  GitBranch,
  MessageSquarePlus,
  PanelBottom,
  PanelLeft,
  PanelRight,
  RefreshCw,
  Save,
  Search,
  Settings,
  Terminal,
  WrapText,
} from "lucide-react";
import { useIDE } from "../state/IDEContext";
import { AGENT_MODES } from "../types/ide";

interface PaletteItem {
  id: string;
  label: string;
  category: string;
  shortcut?: string;
  icon: typeof FileCode2;
  action: () => void;
}

interface CommandPaletteProps {
  onRefreshHealth: () => void;
}

export function CommandPalette({ onRefreshHealth }: CommandPaletteProps) {
  const { state, activeProject, dispatch, saveActiveFile, openDiskFolder } = useIDE();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const isOpen = state.commandPaletteMode !== "closed";
  const isFileMode = state.commandPaletteMode === "files";

  useEffect(() => {
    if (isOpen) {
      setQuery("");
      setActiveIndex(0);
      window.setTimeout(() => inputRef.current?.focus(), 0);
    }
  }, [isOpen, state.commandPaletteMode]);

  const items = useMemo<PaletteItem[]>(() => {
    if (!isOpen) return [];

    const fileItems: PaletteItem[] = Object.values(activeProject.files)
      .filter((f) => !f.deleted)
      .sort((a, b) => a.path.localeCompare(b.path))
      .map((file) => ({
        id: `file:${file.path}`,
        label: file.path,
        category: "File",
        icon: FileCode2,
        action: () => dispatch({ type: "OPEN_FILE", path: file.path }),
      }));

    if (isFileMode) return fileItems;

    const commandItems: PaletteItem[] = [
      {
        id: "cmd:save",
        label: "Save Active File",
        category: "File",
        shortcut: "Ctrl+S",
        icon: Save,
        action: () => void saveActiveFile(),
      },
      {
        id: "cmd:open-folder",
        label: "Open Local Folder from Disk…",
        category: "Project",
        icon: FolderOpen,
        action: () => void openDiskFolder(),
      },
      {
        id: "cmd:new-project",
        label: "New Workspace Project…",
        category: "Project",
        icon: FolderOpen,
        action: () => dispatch({ type: "SET_NEW_PROJECT_OPEN", open: true }),
      },
      {
        id: "cmd:split",
        label: state.layout.splitOpen ? "Close Split Editor" : "Split Editor Right",
        category: "View",
        shortcut: "Ctrl+\\",
        icon: Columns2,
        action: () => dispatch({ type: "TOGGLE_SPLIT" }),
      },
      {
        id: "cmd:left",
        label: state.layout.leftOpen ? "Hide Left Sidebar" : "Show Left Sidebar",
        category: "View",
        shortcut: "Ctrl+B",
        icon: PanelLeft,
        action: () =>
          dispatch({ type: "UPDATE_LAYOUT", patch: { leftOpen: !state.layout.leftOpen } }),
      },
      {
        id: "cmd:right",
        label: state.layout.rightOpen ? "Hide AI Sidebar" : "Show AI Sidebar",
        category: "View",
        shortcut: "Ctrl+L",
        icon: PanelRight,
        action: () =>
          dispatch({ type: "UPDATE_LAYOUT", patch: { rightOpen: !state.layout.rightOpen } }),
      },
      {
        id: "cmd:bottom",
        label: state.layout.bottomOpen ? "Hide Bottom Panel" : "Show Bottom Panel",
        category: "View",
        shortcut: "Ctrl+J",
        icon: PanelBottom,
        action: () =>
          dispatch({ type: "UPDATE_LAYOUT", patch: { bottomOpen: !state.layout.bottomOpen } }),
      },
      {
        id: "cmd:search",
        label: "Search in Project Files",
        category: "Navigation",
        shortcut: "Ctrl+Shift+F",
        icon: Search,
        action: () => dispatch({ type: "SET_LEFT_TAB", tab: "search" }),
      },
      {
        id: "cmd:git",
        label: "Open Git Changes",
        category: "Navigation",
        shortcut: "Ctrl+Shift+G",
        icon: GitBranch,
        action: () => dispatch({ type: "SET_LEFT_TAB", tab: "git" }),
      },
      {
        id: "cmd:terminal",
        label: "Focus Terminal Panel",
        category: "Panel",
        icon: Terminal,
        action: () => dispatch({ type: "SET_BOTTOM_TAB", tab: "terminal" }),
      },
      {
        id: "cmd:problems",
        label: "Focus Problems Panel",
        category: "Panel",
        icon: Terminal,
        action: () => dispatch({ type: "SET_BOTTOM_TAB", tab: "problems" }),
      },
      {
        id: "cmd:logs",
        label: "Focus Logs Panel",
        category: "Panel",
        icon: Terminal,
        action: () => dispatch({ type: "SET_BOTTOM_TAB", tab: "logs" }),
      },
      {
        id: "cmd:new-chat",
        label: "New AI Conversation",
        category: "AI",
        icon: MessageSquarePlus,
        action: () => dispatch({ type: "NEW_CONVERSATION" }),
      },
      ...AGENT_MODES.map((m) => ({
        id: `cmd:mode:${m.id}`,
        label: `Switch Agent Mode: ${m.label}`,
        category: "AI",
        icon: Bot,
        action: () => dispatch({ type: "SET_AGENT_MODE", mode: m.id }),
      })),
      {
        id: "cmd:wrap",
        label: `Toggle Word Wrap (${state.editorPrefs.wordWrap === "on" ? "Off" : "On"})`,
        category: "Editor",
        icon: WrapText,
        action: () =>
          dispatch({
            type: "UPDATE_PREFS",
            patch: { wordWrap: state.editorPrefs.wordWrap === "on" ? "off" : "on" },
          }),
      },
      {
        id: "cmd:memory",
        label: "Project Index & Persistent Memory",
        category: "Intelligence",
        icon: Settings,
        action: () => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "memory" }),
      },
      {
        id: "cmd:models",
        label: "Manage Local Models (Ollama)",
        category: "AI",
        icon: Bot,
        action: () => dispatch({ type: "SET_SETTINGS_OPEN", open: true, tab: "models" }),
      },
      {
        id: "cmd:health",
        label: "Check Backend Health (/api/health)",
        category: "Backend",
        icon: RefreshCw,
        action: onRefreshHealth,
      },
      {
        id: "cmd:settings",
        label: "Open Settings & Diagnostics",
        category: "Preferences",
        shortcut: "Ctrl+,",
        icon: Settings,
        action: () => dispatch({ type: "SET_SETTINGS_OPEN", open: true }),
      },
    ];

    return [...commandItems, ...fileItems];
  }, [isOpen, isFileMode, activeProject.files, state.layout, state.editorPrefs.wordWrap, dispatch, saveActiveFile, openDiskFolder, onRefreshHealth]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items.slice(0, 40);
    return items
      .filter(
        (item) =>
          item.label.toLowerCase().includes(q) || item.category.toLowerCase().includes(q),
      )
      .slice(0, 40);
  }, [items, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!isOpen) return null;

  const runItem = (item: PaletteItem | undefined) => {
    if (!item) return;
    dispatch({ type: "SET_PALETTE", mode: "closed" });
    item.action();
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={isFileMode ? "Quick Open File" : "Command Palette"}
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          dispatch({ type: "SET_PALETTE", mode: "closed" });
        }
      }}
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/55 p-4 pt-16 backdrop-blur-[2px]"
    >
      <div className="animate-ide-in flex w-full max-w-xl flex-col overflow-hidden rounded-xl border border-border-strong bg-surface shadow-2xl">
        <div className="flex items-center gap-2.5 border-b border-border-subtle px-3.5 py-2.5">
          <Search className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setActiveIndex((idx) => Math.min(idx + 1, Math.max(0, filtered.length - 1)));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActiveIndex((idx) => Math.max(idx - 1, 0));
              } else if (event.key === "Enter") {
                event.preventDefault();
                runItem(filtered[activeIndex]);
              } else if (event.key === "Escape") {
                event.preventDefault();
                dispatch({ type: "SET_PALETTE", mode: "closed" });
              }
            }}
            placeholder={
              isFileMode
                ? "Type a file name to open…"
                : "Type a command or file name…"
            }
            className="w-full bg-transparent text-sm text-ink placeholder:text-ink-muted focus:outline-none"
          />
          <button
            type="button"
            onClick={() =>
              dispatch({
                type: "SET_PALETTE",
                mode: isFileMode ? "commands" : "files",
              })
            }
            className="shrink-0 rounded border border-border-subtle bg-surface-elevated px-2 py-0.5 text-[10px] font-medium text-ink-muted hover:text-ink"
          >
            {isFileMode ? "Commands" : "Files"}
          </button>
        </div>

        <ul role="listbox" className="max-h-80 overflow-y-auto p-1.5">
          {filtered.length === 0 ? (
            <li className="px-3 py-6 text-center text-xs text-ink-muted">
              No matching commands or files.
            </li>
          ) : (
            filtered.map((item, idx) => {
              const Icon = item.icon;
              const selected = idx === activeIndex;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={selected}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => runItem(item)}
                    className={`flex w-full items-center justify-between gap-3 rounded-md px-2.5 py-2 text-left text-xs transition-colors ${
                      selected
                        ? "bg-accent-soft text-ink"
                        : "text-ink-secondary hover:bg-surface-hover"
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-2.5">
                      <Icon className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                      <span className="truncate font-medium">{item.label}</span>
                    </span>
                    <span className="flex shrink-0 items-center gap-2">
                      <span className="text-[10px] text-ink-muted">{item.category}</span>
                      {item.shortcut && (
                        <kbd className="rounded border border-border-subtle bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
                          {item.shortcut}
                        </kbd>
                      )}
                    </span>
                  </button>
                </li>
              );
            })
          )}
        </ul>
      </div>
    </div>
  );
}
