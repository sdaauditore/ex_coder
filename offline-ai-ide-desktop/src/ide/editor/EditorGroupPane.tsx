import {
  AlertTriangle,
  ChevronRight,
  Columns2,
  Diff,
  FileCode2,
  Loader2,
  Save,
  X,
} from "lucide-react";
import { useIDE } from "../state/IDEContext";
import type { EditorGroupId } from "../types/ide";
import { MonacoEditorView } from "./MonacoEditorView";

interface EditorGroupPaneProps {
  groupId: EditorGroupId;
  showCloseSplit?: boolean;
}

export function EditorGroupPane({ groupId, showCloseSplit = false }: EditorGroupPaneProps) {
  const { state, activeProject, dispatch, saveActiveFile, loadDiskFile } = useIDE();
  const group = state.groups[groupId];
  const isFocused = state.activeGroup === groupId;
  const activeFile = group.activeTab ? activeProject.files[group.activeTab] : null;
  const isModifiedFromBaseline =
    activeFile &&
    activeFile.baselineContent !== null &&
    activeFile.content !== activeFile.baselineContent;

  return (
    <div
      onMouseDown={() => {
        if (!isFocused) dispatch({ type: "SET_ACTIVE_GROUP", group: groupId });
      }}
      className={`flex h-full min-h-0 min-w-0 flex-1 flex-col bg-canvas ${
        state.layout.splitOpen && isFocused ? "ring-1 ring-inset ring-accent/25" : ""
      }`}
    >
      {/* Tabs bar */}
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border-subtle bg-surface">
        <div
          role="tablist"
          aria-label={groupId === "primary" ? "Primary editor tabs" : "Secondary editor tabs"}
          className="flex h-full min-w-0 flex-1 items-center overflow-x-auto"
        >
          {group.tabs.map((tabPath) => {
            const file = activeProject.files[tabPath];
            if (!file) return null;
            const fileName = tabPath.split("/").pop() ?? tabPath;
            const isActive = group.activeTab === tabPath;
            const isDirty = file.content !== file.savedContent;

            return (
              <div
                key={tabPath}
                role="tab"
                aria-selected={isActive}
                title={tabPath}
                onAuxClick={(event) => {
                  if (event.button === 1) {
                    event.preventDefault();
                    dispatch({ type: "CLOSE_TAB", group: groupId, path: tabPath });
                  }
                }}
                className={`group relative flex h-full shrink-0 items-center gap-1.5 border-r border-border-subtle px-2.5 text-xs transition-colors ${
                  isActive
                    ? "bg-canvas text-ink before:absolute before:inset-x-0 before:top-0 before:h-[2px] before:bg-accent"
                    : "bg-surface text-ink-muted hover:bg-surface-hover hover:text-ink-secondary"
                }`}
              >
                <button
                  type="button"
                  onClick={() =>
                    dispatch({ type: "OPEN_FILE", path: tabPath, group: groupId })
                  }
                  className="flex items-center gap-1.5"
                >
                  <FileCode2 className="h-3.5 w-3.5 shrink-0 text-accent/85" aria-hidden="true" />
                  <span className="max-w-[160px] truncate">{fileName}</span>
                </button>

                <button
                  type="button"
                  aria-label={`Close ${fileName}`}
                  onClick={() =>
                    dispatch({ type: "CLOSE_TAB", group: groupId, path: tabPath })
                  }
                  className="ml-0.5 flex h-4 w-4 items-center justify-center rounded hover:bg-surface-elevated"
                >
                  {isDirty ? (
                    <span
                      title="Unsaved changes"
                      className="h-2 w-2 rounded-full bg-accent group-hover:hidden"
                    />
                  ) : null}
                  <X
                    className={`h-3 w-3 ${isDirty ? "hidden group-hover:block" : "opacity-60 group-hover:opacity-100"}`}
                    aria-hidden="true"
                  />
                </button>
              </div>
            );
          })}
        </div>

        {/* Pane Actions */}
        <div className="flex shrink-0 items-center gap-0.5 px-1.5">
          {activeFile && (
            <>
              <button
                type="button"
                title="Save File (Ctrl+S)"
                aria-label="Save File"
                onClick={() => void saveActiveFile(groupId)}
                className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
              >
                <Save className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
              <button
                type="button"
                title={group.diffMode ? "Exit Diff View" : "Compare with Baseline Diff"}
                aria-label="Toggle Diff View"
                aria-pressed={group.diffMode}
                disabled={!isModifiedFromBaseline && !group.diffMode}
                onClick={() =>
                  dispatch({
                    type: "SET_GROUP_DIFF",
                    group: groupId,
                    diffMode: !group.diffMode,
                  })
                }
                className={`rounded p-1 transition-colors disabled:opacity-35 ${
                  group.diffMode
                    ? "bg-accent-soft text-accent"
                    : "text-ink-muted hover:bg-surface-hover hover:text-ink"
                }`}
              >
                <Diff className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </>
          )}
          {groupId === "primary" && !state.layout.splitOpen && (
            <button
              type="button"
              title="Split Editor Right (Ctrl+\)"
              aria-label="Split Editor Right"
              onClick={() => dispatch({ type: "TOGGLE_SPLIT" })}
              className="hidden rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink md:inline-flex"
            >
              <Columns2 className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
          {showCloseSplit && (
            <button
              type="button"
              title="Close Split Group"
              aria-label="Close Split Group"
              onClick={() => dispatch({ type: "TOGGLE_SPLIT" })}
              className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
        </div>
      </div>

      {/* Breadcrumbs */}
      {activeFile && (
        <div className="flex h-6 shrink-0 items-center justify-between border-b border-border-subtle/60 bg-canvas px-3 text-[11px] text-ink-muted">
          <div className="flex min-w-0 items-center gap-1 overflow-hidden">
            {activeFile.path.split("/").map((segment, index, arr) => (
              <span key={`${segment}-${index}`} className="flex items-center gap-1">
                {index > 0 && <ChevronRight className="h-3 w-3 shrink-0 opacity-60" aria-hidden="true" />}
                <span
                  className={
                    index === arr.length - 1
                      ? "truncate font-medium text-ink-secondary"
                      : "truncate"
                  }
                >
                  {segment}
                </span>
              </span>
            ))}
          </div>
          <div className="flex shrink-0 items-center gap-2 text-[10px]">
            {group.diffMode && (
              <span className="rounded bg-accent-soft px-1.5 py-0.5 font-medium text-accent">
                DIFF
              </span>
            )}
            {activeFile.content !== activeFile.savedContent && (
              <span className="text-warn">Unsaved</span>
            )}
          </div>
        </div>
      )}

      {/* External Modification Banner */}
      {activeFile?.externallyModified && (
        <div
          role="alert"
          className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-warn/40 bg-warn/10 px-3 py-1.5 text-[11px] text-ink"
        >
          <span className="flex items-center gap-1.5 text-warn">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>
              {activeFile.externalDeleted
                ? "This file was deleted externally on disk."
                : "This file was modified externally on disk."}
            </span>
          </span>
          <div className="flex items-center gap-1.5">
            {!activeFile.externalDeleted && (
              <button
                type="button"
                onClick={() => void loadDiskFile(activeFile.path, true)}
                className="rounded border border-warn/40 bg-surface px-2 py-0.5 text-[10.5px] font-medium text-ink hover:bg-surface-hover"
              >
                Reload from Disk
              </button>
            )}
            <button
              type="button"
              onClick={() => void saveActiveFile(groupId, true)}
              className="rounded bg-warn px-2 py-0.5 text-[10.5px] font-medium text-canvas hover:brightness-110"
            >
              Overwrite Disk
            </button>
          </div>
        </div>
      )}

      {/* Editor Body */}
      <div className="flex min-h-0 flex-1 flex-col">
        {activeFile ? (
          activeFile.loading ? (
            <div className="flex h-full items-center justify-center gap-2 text-xs text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden="true" />
              Reading {activeFile.path} from disk…
            </div>
          ) : activeFile.loadError ? (
            <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center">
              <AlertTriangle className="h-5 w-5 text-warn" aria-hidden="true" />
              <p className="text-xs font-medium text-ink">Unable to open file</p>
              <p className="max-w-md text-[11px] text-ink-muted">{activeFile.loadError}</p>
            </div>
          ) : (
            <MonacoEditorView
              projectId={activeProject.id}
              file={activeFile}
              diffMode={group.diffMode}
              prefs={state.editorPrefs}
              reveal={
                group.pendingReveal?.path === activeFile.path ? group.pendingReveal : null
              }
              onRevealHandled={() => dispatch({ type: "CLEAR_REVEAL", group: groupId })}
              onFocus={() => dispatch({ type: "SET_ACTIVE_GROUP", group: groupId })}
              onChange={(content) =>
                dispatch({ type: "UPDATE_FILE_CONTENT", path: activeFile.path, content })
              }
              onCursorChange={(pos) => dispatch({ type: "SET_CURSOR", group: groupId, pos })}
            />
          )
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
            <p className="text-sm font-medium text-ink-secondary">No file open</p>
            <div className="grid grid-cols-1 gap-1.5 text-xs text-ink-muted">
              <div>
                <kbd className="rounded border border-border-subtle bg-surface px-1.5 py-0.5 font-mono text-[10px]">
                  Ctrl+P
                </kbd>{" "}
                Quick Open File
              </div>
              <div>
                <kbd className="rounded border border-border-subtle bg-surface px-1.5 py-0.5 font-mono text-[10px]">
                  Ctrl+K
                </kbd>{" "}
                Command Palette
              </div>
              <div>
                <kbd className="rounded border border-border-subtle bg-surface px-1.5 py-0.5 font-mono text-[10px]">
                  Ctrl+\
                </kbd>{" "}
                Toggle Split Editor
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
