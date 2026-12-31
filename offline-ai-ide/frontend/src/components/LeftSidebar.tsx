import { Files, GitBranch, History, Search, Settings } from "lucide-react";
import { useIDE } from "../state/IDEContext";
import type { LeftSidebarTab } from "../types/ide";
import { ExplorerView } from "../sidebar/ExplorerView";
import { GitView } from "../sidebar/GitView";
import { HistoryView } from "../sidebar/HistoryView";
import { SearchView } from "../sidebar/SearchView";

const TABS: Array<{ id: LeftSidebarTab; label: string; icon: typeof Files }> = [
  { id: "explorer", label: "Explorer", icon: Files },
  { id: "search", label: "Search (Ctrl+Shift+F)", icon: Search },
  { id: "git", label: "Git Changes (Ctrl+Shift+G)", icon: GitBranch },
  { id: "history", label: "Conversation History", icon: History },
];

export function LeftSidebar() {
  const { state, gitChanges, dispatch } = useIDE();

  return (
    <aside
      aria-label="Left workspace sidebar"
      className="flex h-full min-h-0 w-full flex-row border-r border-border-subtle bg-surface"
    >
      {/* Activity Rail */}
      <div className="flex w-11 shrink-0 flex-col items-center justify-between border-r border-border-subtle bg-canvas/50 py-2">
        <nav aria-label="Sidebar sections" className="flex flex-col items-center gap-1">
          {TABS.map(({ id, label, icon: Icon }) => {
            const isActive = state.leftTab === id;
            return (
              <button
                key={id}
                type="button"
                title={label}
                aria-label={label}
                aria-current={isActive ? "page" : undefined}
                onClick={() => dispatch({ type: "SET_LEFT_TAB", tab: id })}
                className={`relative flex h-8 w-8 items-center justify-center rounded-md transition-colors ${
                  isActive
                    ? "bg-surface-elevated text-ink before:absolute before:top-1.5 before:bottom-1.5 before:-left-1.5 before:w-0.5 before:rounded-full before:bg-accent"
                    : "text-ink-muted hover:bg-surface-hover hover:text-ink"
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                {id === "git" && gitChanges.length > 0 && (
                  <span className="absolute -top-0.5 -right-0.5 flex h-3.5 min-w-3.5 items-center justify-center rounded-full bg-accent px-0.5 text-[9px] font-bold text-canvas">
                    {gitChanges.length}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <button
          type="button"
          title="Settings (Ctrl+,)"
          aria-label="Open Settings"
          onClick={() => dispatch({ type: "SET_SETTINGS_OPEN", open: true })}
          className="flex h-8 w-8 items-center justify-center rounded-md text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
        >
          <Settings className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      {/* Active Sidebar View */}
      <div className="min-h-0 min-w-0 flex-1">
        {state.leftTab === "explorer" && <ExplorerView />}
        {state.leftTab === "search" && <SearchView />}
        {state.leftTab === "git" && <GitView />}
        {state.leftTab === "history" && <HistoryView />}
      </div>
    </aside>
  );
}
