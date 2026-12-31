import { Activity, Bot, History, MessageSquare } from "lucide-react";
import type { HealthState } from "../hooks/useBackendHealth";
import type { UseModelsResult } from "../hooks/useModels";
import type { BackendHealth } from "../services/health";
import { useIDE } from "../state/IDEContext";
import type { RightSidebarTab } from "../types/ide";
import { ActivityView } from "../chat/ActivityView";
import { AgentRunView } from "../chat/AgentRunView";
import { ChatView } from "../chat/ChatView";
import { HistoryView } from "../sidebar/HistoryView";

interface RightSidebarProps {
  healthState: HealthState;
  healthData: BackendHealth | null;
  modelsState: UseModelsResult;
}

const TABS: Array<{ id: RightSidebarTab; label: string; icon: typeof MessageSquare }> = [
  { id: "chat", label: "Chat", icon: MessageSquare },
  { id: "agent", label: "Agent", icon: Bot },
  { id: "history", label: "History", icon: History },
  { id: "activity", label: "Activity", icon: Activity },
];

export function RightSidebar({ healthState, healthData, modelsState }: RightSidebarProps) {
  const { state, dispatch } = useIDE();

  return (
    <aside
      aria-label="AI assistant sidebar"
      className="flex h-full min-h-0 w-full flex-col border-l border-border-subtle bg-surface"
    >
      <div
        role="tablist"
        aria-label="AI sidebar tabs"
        className="flex h-9 shrink-0 items-center border-b border-border-subtle px-2"
      >
        {TABS.map(({ id, label, icon: Icon }) => {
          const isActive = state.rightTab === id;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={isActive}
              onClick={() => dispatch({ type: "SET_RIGHT_TAB", tab: id })}
              className={`relative flex h-full items-center gap-1.5 px-2.5 text-xs font-medium transition-colors ${
                isActive
                  ? "text-ink before:absolute before:inset-x-1.5 before:bottom-0 before:h-[2px] before:rounded-full before:bg-accent"
                  : "text-ink-muted hover:text-ink-secondary"
              }`}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{label}</span>
            </button>
          );
        })}
      </div>

      <div className="min-h-0 flex-1">
        {state.rightTab === "chat" && <ChatView modelsState={modelsState} />}
        {state.rightTab === "agent" && <AgentRunView modelsState={modelsState} />}
        {state.rightTab === "history" && <HistoryView compact />}
        {state.rightTab === "activity" && (
          <ActivityView
            healthState={healthState}
            healthData={healthData}
            modelsState={modelsState}
          />
        )}
      </div>
    </aside>
  );
}
