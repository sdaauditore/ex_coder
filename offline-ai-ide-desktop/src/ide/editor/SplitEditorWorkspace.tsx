import { useEffect, useRef } from "react";
import * as monaco from "monaco-editor";
import { ResizeHandle } from "../components/ResizeHandle";
import { ensureMonacoInitialized } from "../services/monaco";
import { useIDE } from "../state/IDEContext";
import type { ProblemMarker } from "../types/ide";
import { EditorGroupPane } from "./EditorGroupPane";

function mapSeverity(severity: monaco.MarkerSeverity): ProblemMarker["severity"] {
  if (severity === monaco.MarkerSeverity.Error) return "error";
  if (severity === monaco.MarkerSeverity.Warning) return "warning";
  return "info";
}

function decodeModelPath(uri: monaco.Uri, projectId: string): string | null {
  const prefix = `/${encodeURIComponent(projectId)}/`;
  if (uri.authority !== "offline-ide" || !uri.path.startsWith(prefix)) return null;
  return uri.path
    .slice(prefix.length)
    .split("/")
    .map((segment) => decodeURIComponent(segment))
    .join("/");
}

export function SplitEditorWorkspace() {
  const { state, activeProject, dispatch } = useIDE();
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Listen to live Monaco diagnostics (TS/JS/JSON/CSS/HTML) and feed the Problems panel.
  useEffect(() => {
    ensureMonacoInitialized();
    let timer: number | null = null;

    const syncMarkers = () => {
      const markers = monaco.editor.getModelMarkers({});
      const problems: ProblemMarker[] = [];

      for (const marker of markers) {
        const path = decodeModelPath(marker.resource, activeProject.id);
        if (!path) continue;
        const file = activeProject.files[path];
        if (!file || file.deleted) continue;
        if (
          marker.severity !== monaco.MarkerSeverity.Error &&
          marker.severity !== monaco.MarkerSeverity.Warning &&
          marker.severity !== monaco.MarkerSeverity.Info
        ) {
          continue;
        }
        problems.push({
          id: `${path}:${marker.startLineNumber}:${marker.startColumn}:${marker.message}`,
          path,
          severity: mapSeverity(marker.severity),
          message: marker.message,
          line: marker.startLineNumber,
          column: marker.startColumn,
          source: marker.source,
        });
      }

      dispatch({ type: "SET_PROBLEMS", markers: problems });
    };

    const disposable = monaco.editor.onDidChangeMarkers(() => {
      if (timer !== null) window.clearTimeout(timer);
      timer = window.setTimeout(syncMarkers, 120);
    });

    syncMarkers();

    return () => {
      disposable.dispose();
      if (timer !== null) window.clearTimeout(timer);
    };
  }, [activeProject.id, activeProject.files, dispatch]);

  if (!state.layout.splitOpen) {
    return (
      <div ref={containerRef} className="flex h-full min-h-0 min-w-0 flex-1">
        <EditorGroupPane groupId="primary" />
      </div>
    );
  }

  const ratioPct = Math.round(state.layout.splitRatio * 1000) / 10;

  return (
    <div ref={containerRef} className="flex h-full min-h-0 min-w-0 flex-1 flex-row">
      <div style={{ width: `${ratioPct}%` }} className="flex min-h-0 min-w-0">
        <EditorGroupPane groupId="primary" />
      </div>

      <ResizeHandle
        direction="horizontal"
        ariaLabel="Resize split editor panels"
        onDragDelta={(delta) => {
          const width = containerRef.current?.getBoundingClientRect().width ?? 0;
          if (width <= 0) return;
          const next = Math.min(0.75, Math.max(0.25, state.layout.splitRatio + delta / width));
          dispatch({ type: "UPDATE_LAYOUT", patch: { splitRatio: next } });
        }}
        onReset={() => dispatch({ type: "UPDATE_LAYOUT", patch: { splitRatio: 0.5 } })}
      />

      <div className="flex min-h-0 min-w-0 flex-1">
        <EditorGroupPane groupId="secondary" showCloseSplit />
      </div>
    </div>
  );
}
