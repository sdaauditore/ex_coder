import { useEffect, useState } from "react";
import { ArrowUp, Folder, FolderOpen, HardDrive, Loader2 } from "lucide-react";
import {
  browseDirectories,
  getWorkspaceInfo,
  type BrowseResponse,
} from "../services/fs";
import { useIDE } from "../state/IDEContext";
import { Modal } from "./Modal";

export function OpenFolderModal() {
  const { state, dispatch, openBackendDirectory } = useIDE();
  const [browse, setBrowse] = useState<BrowseResponse | null>(null);
  const [recents, setRecents] = useState<string[]>([]);
  const [pathInput, setPathInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDir = async (targetPath?: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await browseDirectories(targetPath);
      setBrowse(data);
      setPathInput(data.current);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to list directory.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!state.openFolderModalOpen) return;
    void loadDir();
    void getWorkspaceInfo()
      .then((info) => setRecents(info.recent_workspaces))
      .catch(() => setRecents([]));
  }, [state.openFolderModalOpen]);

  const handleOpen = async (target: string) => {
    const clean = target.trim();
    if (!clean) return;
    setLoading(true);
    setError(null);
    try {
      await openBackendDirectory(clean);
      dispatch({ type: "SET_OPEN_FOLDER_MODAL", open: false });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to open project directory.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      open={state.openFolderModalOpen}
      title="Open Project Directory"
      subtitle="Browse your local disk or paste an absolute path. Operations stay strictly scoped to the opened folder."
      maxWidthClass="max-w-2xl"
      onClose={() => dispatch({ type: "SET_OPEN_FOLDER_MODAL", open: false })}
    >
      <div className="space-y-4 p-5">
        {/* Path bar */}
        <div className="flex gap-2">
          <input
            type="text"
            value={pathInput}
            onChange={(event) => setPathInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void loadDir(pathInput);
            }}
            placeholder="D:\path\to\your\project"
            className="flex-1 rounded-md border border-border-subtle bg-canvas px-3 py-1.5 font-mono text-xs text-ink focus:border-accent focus:outline-none"
          />
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadDir(pathInput)}
            className="rounded-md border border-border-subtle bg-surface-elevated px-3 py-1.5 text-xs text-ink hover:border-accent/60 disabled:opacity-50"
          >
            Go
          </button>
          <button
            type="button"
            disabled={loading || !pathInput.trim()}
            onClick={() => void handleOpen(pathInput)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-md bg-accent px-3 py-1.5 text-xs font-medium text-canvas hover:bg-accent-hover disabled:opacity-40"
          >
            <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
            Open This Folder
          </button>
        </div>

        {/* Drive roots */}
        {browse && browse.roots.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            {browse.roots.map((root) => (
              <button
                key={root}
                type="button"
                onClick={() => void loadDir(root)}
                className="inline-flex items-center gap-1 rounded border border-border-subtle bg-canvas px-2 py-0.5 font-mono text-[11px] text-ink-secondary hover:border-accent/60 hover:text-ink"
              >
                <HardDrive className="h-3 w-3 text-accent" aria-hidden="true" />
                {root}
              </button>
            ))}
            {browse.parent && (
              <button
                type="button"
                onClick={() => void loadDir(browse.parent ?? undefined)}
                className="inline-flex items-center gap-1 rounded border border-border-subtle bg-surface-elevated px-2 py-0.5 text-[11px] text-ink hover:border-accent/60"
              >
                <ArrowUp className="h-3 w-3" aria-hidden="true" />
                Parent
              </button>
            )}
          </div>
        )}

        {error && (
          <div role="alert" className="rounded-md border border-err/40 bg-err/10 px-3 py-2 text-xs text-err">
            {error}
          </div>
        )}

        {/* Directory list */}
        <div className="max-h-64 overflow-y-auto rounded-lg border border-border-subtle bg-canvas/70">
          {loading ? (
            <div className="flex items-center justify-center gap-2 py-8 text-xs text-ink-muted">
              <Loader2 className="h-4 w-4 animate-spin text-accent" aria-hidden="true" />
              Loading directories…
            </div>
          ) : !browse || browse.directories.length === 0 ? (
            <div className="py-8 text-center text-xs text-ink-muted">
              No visible subdirectories in this folder.
            </div>
          ) : (
            <ul className="divide-y divide-border-subtle/50">
              {browse.directories.map((dir) => (
                <li
                  key={dir.path}
                  className="group flex items-center justify-between gap-2 px-3 py-1.5 text-xs hover:bg-surface-hover"
                >
                  <button
                    type="button"
                    onClick={() => void loadDir(dir.path)}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left text-ink"
                  >
                    <Folder className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                    <span className="truncate font-medium">{dir.name}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleOpen(dir.path)}
                    className="hidden shrink-0 rounded border border-border-subtle bg-surface px-2 py-0.5 text-[10px] font-medium text-accent hover:border-accent/60 group-hover:inline-flex"
                  >
                    Open
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        {/* Recent workspaces */}
        {recents.length > 0 && (
          <div className="space-y-1.5">
            <div className="text-[10px] font-semibold tracking-wider text-ink-muted uppercase">
              Recent Workspaces
            </div>
            <ul className="space-y-1">
              {recents.slice(0, 5).map((r) => (
                <li key={r}>
                  <button
                    type="button"
                    onClick={() => void handleOpen(r)}
                    className="flex w-full items-center gap-2 rounded-md border border-border-subtle bg-canvas/50 px-2.5 py-1.5 text-left font-mono text-[11px] text-ink-secondary hover:border-accent/50 hover:text-ink"
                  >
                    <FolderOpen className="h-3.5 w-3.5 shrink-0 text-accent" aria-hidden="true" />
                    <span className="truncate">{r}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Modal>
  );
}
