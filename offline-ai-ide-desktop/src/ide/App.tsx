import { useEffect, useRef } from "react";
import { BottomPanel } from "./components/BottomPanel";
import { CommandPalette } from "./components/CommandPalette";
import { LeftSidebar } from "./components/LeftSidebar";
import { NewProjectModal } from "./components/NewProjectModal";
import { OpenFolderModal } from "./components/OpenFolderModal";
import { ResizeHandle } from "./components/ResizeHandle";
import { RightSidebar } from "./components/RightSidebar";
import { StatusBar } from "./components/StatusBar";
import { TopBar } from "./components/TopBar";
import { SplitEditorWorkspace } from "./editor/SplitEditorWorkspace";
import { useBackendHealth } from "./hooks/useBackendHealth";
import { useKeyboardShortcuts } from "./hooks/useKeyboardShortcuts";
import { useModels } from "./hooks/useModels";
import { SettingsModal } from "./settings/SettingsModal";
import { IDEProvider, useIDE } from "./state/IDEContext";

function IDEShell() {
  const { state, dispatch } = useIDE();
  const health = useBackendHealth();
  const modelsState = useModels();
  const prevHealthStateRef = useRef(health.state);

  useKeyboardShortcuts();

  // Log real backend health transitions into the bottom Logs panel.
  useEffect(() => {
    if (prevHealthStateRef.current === health.state) return;
    prevHealthStateRef.current = health.state;
    const level =
      health.state === "online" ? "info" : health.state === "degraded" ? "warn" : "error";
    const msg =
      health.state === "online"
        ? `Connected to FastAPI backend (SQLite ${health.data?.database.sqlite_version ?? "ok"}).`
        : health.error ?? `Backend status changed to ${health.state}.`;
    dispatch({ type: "ADD_LOG", level, source: "api", message: msg });
  }, [health.state, health.error, health.data?.database.sqlite_version, dispatch]);

  const handleRefreshHealth = () => {
    void health.refresh();
    void modelsState.refresh();
    dispatch({
      type: "ADD_TOOL_RUN",
      entry: { tool: "api.health", target: "/api/health", status: "ok", durationMs: 0 },
    });
  };

  return (
    <div className="flex h-full flex-col overflow-hidden bg-canvas text-ink">
      <TopBar
        healthState={health.state}
        isHealthRefreshing={health.isRefreshing}
        onRefreshHealth={handleRefreshHealth}
        modelsState={modelsState}
      />

      <div className="relative flex min-h-0 flex-1 overflow-hidden">
        {/* Left Sidebar */}
        {state.layout.leftOpen && (
          <>
            <div
              style={{ width: `${state.layout.leftWidth}px` }}
              className="flex h-full max-w-[85vw] shrink-0 max-md:absolute max-md:inset-y-0 max-md:left-0 max-md:z-30 max-md:shadow-2xl"
            >
              <LeftSidebar />
            </div>
            <div className="hidden md:flex">
              <ResizeHandle
                direction="horizontal"
                ariaLabel="Resize left sidebar"
                onDragDelta={(delta) => {
                  const next = Math.min(460, Math.max(200, state.layout.leftWidth + delta));
                  dispatch({ type: "UPDATE_LAYOUT", patch: { leftWidth: next } });
                }}
                onReset={() => dispatch({ type: "UPDATE_LAYOUT", patch: { leftWidth: 260 } })}
              />
            </div>
          </>
        )}

        {/* Center Column: Split Monaco Editor + Bottom Panel */}
        <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-canvas">
          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <SplitEditorWorkspace />
          </div>

          {state.layout.bottomOpen && (
            <>
              <ResizeHandle
                direction="vertical"
                ariaLabel="Resize bottom panel"
                onDragDelta={(delta) => {
                  const next = Math.min(520, Math.max(110, state.layout.bottomHeight - delta));
                  dispatch({ type: "UPDATE_LAYOUT", patch: { bottomHeight: next } });
                }}
                onReset={() => dispatch({ type: "UPDATE_LAYOUT", patch: { bottomHeight: 210 } })}
              />
              <div
                style={{ height: `${state.layout.bottomHeight}px` }}
                className="flex min-h-0 shrink-0 flex-col"
              >
                <BottomPanel />
              </div>
            </>
          )}
        </main>

        {/* Right AI Sidebar */}
        {state.layout.rightOpen && (
          <>
            <div className="hidden md:flex">
              <ResizeHandle
                direction="horizontal"
                ariaLabel="Resize right AI sidebar"
                onDragDelta={(delta) => {
                  const next = Math.min(520, Math.max(260, state.layout.rightWidth - delta));
                  dispatch({ type: "UPDATE_LAYOUT", patch: { rightWidth: next } });
                }}
                onReset={() => dispatch({ type: "UPDATE_LAYOUT", patch: { rightWidth: 340 } })}
              />
            </div>
            <div
              style={{ width: `${state.layout.rightWidth}px` }}
              className="flex h-full max-w-[90vw] shrink-0 max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-30 max-lg:shadow-2xl"
            >
              <RightSidebar
                healthState={health.state}
                healthData={health.data}
                modelsState={modelsState}
              />
            </div>
          </>
        )}
      </div>

      <StatusBar healthState={health.state} healthData={health.data} />

      <CommandPalette onRefreshHealth={handleRefreshHealth} />
      <SettingsModal
        healthState={health.state}
        healthData={health.data}
        healthError={health.error}
        lastCheckedAt={health.lastCheckedAt}
        isRefreshing={health.isRefreshing}
        onRefreshHealth={handleRefreshHealth}
        modelsState={modelsState}
      />
      <NewProjectModal />
      <OpenFolderModal />
    </div>
  );
}

export function App() {
  return (
    <IDEProvider>
      <IDEShell />
    </IDEProvider>
  );
}
