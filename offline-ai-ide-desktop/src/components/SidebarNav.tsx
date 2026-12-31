import {
  Box,
  Code2,
  Cpu,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Sparkles,
} from "lucide-react";
import type { ScreenId } from "../types/app";

interface NavItem {
  id: ScreenId;
  label: string;
  icon: typeof Sparkles;
  section: "setup" | "workspace";
}

const NAV_ITEMS: NavItem[] = [
  { id: "welcome", label: "Welcome", icon: Sparkles, section: "setup" },
  { id: "hardware", label: "Hardware Setup", icon: Cpu, section: "setup" },
  { id: "models", label: "Model Config", icon: Box, section: "setup" },
  { id: "ide", label: "Main IDE", icon: Code2, section: "workspace" },
  { id: "settings", label: "Settings", icon: Settings, section: "workspace" },
];

interface SidebarNavProps {
  activeScreen: ScreenId;
  collapsed: boolean;
  setupCompleted: boolean;
  onSelect: (screen: ScreenId) => void;
  onToggleCollapse: () => void;
}

export function SidebarNav({
  activeScreen,
  collapsed,
  setupCompleted,
  onSelect,
  onToggleCollapse,
}: SidebarNavProps) {
  return (
    <aside
      className={`flex shrink-0 flex-col border-r border-border-subtle bg-surface transition-[width] duration-150 ${
        collapsed ? "w-14" : "w-56"
      }`}
    >
      {/* Brand header */}
      <div className="flex h-12 shrink-0 items-center justify-between border-b border-border-subtle px-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent ring-1 ring-accent/30">
            <Code2 className="h-4 w-4" aria-hidden="true" />
          </div>
          {!collapsed && (
            <div className="min-w-0">
              <div className="truncate text-xs font-semibold tracking-tight text-ink">
                Offline AI IDE
              </div>
              <div className="text-[10px] text-ink-muted">Desktop Foundation</div>
            </div>
          )}
        </div>
      </div>

      {/* Navigation items */}
      <nav aria-label="Application screens" className="flex-1 space-y-1 p-2">
        {!collapsed && (
          <div className="px-2 pb-1 pt-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Initial Setup
          </div>
        )}
        {NAV_ITEMS.filter((item) => item.section === "setup").map(({ id, label, icon: Icon }) => {
          const isActive = activeScreen === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onSelect(id)}
              title={collapsed ? label : undefined}
              aria-current={isActive ? "page" : undefined}
              className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-xs font-medium transition-colors ${
                isActive
                  ? "bg-accent-soft text-ink ring-1 ring-accent/30"
                  : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
              } ${collapsed ? "justify-center px-0" : ""}`}
            >
              <Icon className={`h-4 w-4 shrink-0 ${isActive ? "text-accent" : "text-ink-muted"}`} aria-hidden="true" />
              {!collapsed && <span className="truncate">{label}</span>}
            </button>
          );
        })}

        {!collapsed && (
          <div className="px-2 pb-1 pt-4 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
            Workspace
          </div>
        )}
        {collapsed && <div className="my-2 border-t border-border-subtle" />}

        {NAV_ITEMS.filter((item) => item.section === "workspace").map(({ id, label, icon: Icon }) => {
          const isActive = activeScreen === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onSelect(id)}
              title={collapsed ? label : undefined}
              aria-current={isActive ? "page" : undefined}
              className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left text-xs font-medium transition-colors ${
                isActive
                  ? "bg-accent-soft text-ink ring-1 ring-accent/30"
                  : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
              } ${collapsed ? "justify-center px-0" : ""}`}
            >
              <Icon className={`h-4 w-4 shrink-0 ${isActive ? "text-accent" : "text-ink-muted"}`} aria-hidden="true" />
              {!collapsed && <span className="truncate">{label}</span>}
            </button>
          );
        })}
      </nav>

      {/* Footer status & collapse toggle */}
      <div className="border-t border-border-subtle p-2">
        {!collapsed && (
          <div className="mb-2 flex items-center gap-2 rounded-md bg-canvas/70 px-2.5 py-1.5 text-[11px]">
            <span
              className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                setupCompleted ? "bg-ok" : "bg-warn"
              }`}
              aria-hidden="true"
            />
            <span className="truncate text-ink-secondary">
              {setupCompleted ? "Setup completed" : "First-launch setup"}
            </span>
          </div>
        )}
        <button
          type="button"
          onClick={onToggleCollapse}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink ${
            collapsed ? "justify-center px-0" : ""
          }`}
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
          ) : (
            <>
              <PanelLeftClose className="h-4 w-4" aria-hidden="true" />
              <span>Collapse</span>
            </>
          )}
        </button>
      </div>
    </aside>
  );
}
