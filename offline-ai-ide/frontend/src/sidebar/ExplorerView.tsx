import { useEffect, useMemo, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Columns2,
  FileCode2,
  FilePlus2,
  Folder,
  FolderOpen,
  FolderPlus,
  Pencil,
  RefreshCw,
  Trash2,
  ChevronsDownUp,
} from "lucide-react";
import { useIDE } from "../state/IDEContext";

interface TreeNode {
  name: string;
  path: string;
  type: "file" | "folder";
  children: TreeNode[];
}

function buildTree(filePaths: string[], folderPaths: string[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", type: "folder", children: [] };
  const folderMap = new Map<string, TreeNode>([["", root]]);

  const ensureFolder = (folderPath: string): TreeNode => {
    const existing = folderMap.get(folderPath);
    if (existing) return existing;
    const parts = folderPath.split("/");
    const parentPath = parts.slice(0, -1).join("/");
    const parent = ensureFolder(parentPath);
    const node: TreeNode = {
      name: parts[parts.length - 1],
      path: folderPath,
      type: "folder",
      children: [],
    };
    parent.children.push(node);
    folderMap.set(folderPath, node);
    return node;
  };

  for (const folder of folderPaths) {
    ensureFolder(folder);
  }

  for (const filePath of filePaths) {
    const parts = filePath.split("/");
    const parentPath = parts.slice(0, -1).join("/");
    const parent = ensureFolder(parentPath);
    parent.children.push({
      name: parts[parts.length - 1],
      path: filePath,
      type: "file",
      children: [],
    });
  }

  const sortNodes = (nodes: TreeNode[]): TreeNode[] => {
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === "folder" ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    for (const node of nodes) {
      if (node.children.length > 0) sortNodes(node.children);
    }
    return nodes;
  };

  return sortNodes(root.children);
}

export function ExplorerView() {
  const {
    state,
    activeProject,
    gitChanges,
    dispatch,
    openDiskFolder,
    refreshDiskTree,
    createEntry,
    renameEntry,
    deleteEntry,
  } = useIDE();
  const [expanded, setExpanded] = useState<Set<string>>(
    () => new Set(activeProject.folders),
  );

  useEffect(() => {
    setExpanded(
      new Set(
        activeProject.folders.length <= 25
          ? activeProject.folders
          : activeProject.folders.filter((f) => !f.includes("/")),
      ),
    );
    setCreating(null);
    setRenaming(null);
    setConfirmDelete(null);
  }, [activeProject.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const [creating, setCreating] = useState<{ kind: "file" | "folder"; parent: string } | null>(null);
  const [newName, setNewName] = useState("");
  const [renaming, setRenaming] = useState<{ path: string; isFolder: boolean } | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<{ path: string; isFolder: boolean } | null>(null);

  const visibleFilePaths = useMemo(
    () =>
      Object.values(activeProject.files)
        .filter((f) => !f.deleted)
        .map((f) => f.path),
    [activeProject.files],
  );

  const tree = useMemo(
    () => buildTree(visibleFilePaths, activeProject.folders),
    [visibleFilePaths, activeProject.folders],
  );

  const changeMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const ch of gitChanges) map.set(ch.path, ch.kind);
    return map;
  }, [gitChanges]);

  const activeFilePath = state.groups[state.activeGroup].activeTab;

  const toggleFolder = (path: string) => {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  };

  const submitCreate = () => {
    if (!creating) return;
    const trimmed = newName.trim().replace(/^\/+|\/+$/g, "");
    if (!trimmed) {
      setCreating(null);
      return;
    }
    const target = creating.parent ? `${creating.parent}/${trimmed}` : trimmed;
    void createEntry(creating.kind, target);
    if (creating.kind === "folder") {
      setExpanded((prev) => new Set([...prev, target]));
    }
    if (creating.parent) {
      setExpanded((prev) => new Set([...prev, creating.parent]));
    }
    setCreating(null);
    setNewName("");
  };

  const submitRename = () => {
    if (!renaming) return;
    const trimmed = renameValue.trim().replace(/^\/+|\/+$/g, "");
    if (trimmed) {
      const parts = renaming.path.split("/");
      parts[parts.length - 1] = trimmed;
      const newPath = parts.join("/");
      void renameEntry(renaming.path, newPath, renaming.isFolder);
    }
    setRenaming(null);
    setRenameValue("");
  };

  const renderNode = (node: TreeNode, depth: number) => {
    const paddingLeft = 8 + depth * 12;

    if (renaming?.path === node.path) {
      return (
        <div
          key={node.path}
          style={{ paddingLeft }}
          className="flex items-center gap-1 pr-2 py-0.5"
        >
          <input
            autoFocus
            type="text"
            value={renameValue}
            onChange={(event) => setRenameValue(event.target.value)}
            onBlur={submitRename}
            onKeyDown={(event) => {
              if (event.key === "Enter") submitRename();
              if (event.key === "Escape") {
                setRenaming(null);
                setRenameValue("");
              }
            }}
            className="w-full rounded border border-accent bg-canvas px-1.5 py-0.5 text-xs text-ink focus:outline-none"
          />
        </div>
      );
    }

    if (node.type === "folder") {
      const isOpen = expanded.has(node.path);
      return (
        <div key={node.path}>
          <div
            style={{ paddingLeft }}
            className="group flex h-7 items-center justify-between gap-1 pr-1.5 text-xs text-ink-secondary transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <button
              type="button"
              onClick={() => toggleFolder(node.path)}
              className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
            >
              {isOpen ? (
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
              )}
              {isOpen ? (
                <FolderOpen className="h-3.5 w-3.5 shrink-0 text-accent/90" aria-hidden="true" />
              ) : (
                <Folder className="h-3.5 w-3.5 shrink-0 text-accent/80" aria-hidden="true" />
              )}
              <span className="truncate font-medium">{node.name}</span>
            </button>
            <div className="hidden shrink-0 items-center gap-0.5 group-hover:flex">
              <button
                type="button"
                title="New file inside folder"
                aria-label={`New file in ${node.path}`}
                onClick={() => {
                  setExpanded((prev) => new Set([...prev, node.path]));
                  setCreating({ kind: "file", parent: node.path });
                  setNewName("");
                }}
                className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-ink"
              >
                <FilePlus2 className="h-3 w-3" aria-hidden="true" />
              </button>
              <button
                type="button"
                title="Rename folder"
                aria-label={`Rename ${node.path}`}
                onClick={() => {
                  setRenaming({ path: node.path, isFolder: true });
                  setRenameValue(node.name);
                }}
                className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-ink"
              >
                <Pencil className="h-3 w-3" aria-hidden="true" />
              </button>
              <button
                type="button"
                title="Delete folder"
                aria-label={`Delete ${node.path}`}
                onClick={() => setConfirmDelete({ path: node.path, isFolder: true })}
                className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-err"
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
              </button>
            </div>
          </div>

          {isOpen && (
            <div>
              {creating?.parent === node.path && (
                <div style={{ paddingLeft: paddingLeft + 16 }} className="pr-2 py-0.5">
                  <input
                    autoFocus
                    type="text"
                    value={newName}
                    placeholder={creating.kind === "file" ? "filename.ts" : "folder-name"}
                    onChange={(event) => setNewName(event.target.value)}
                    onBlur={submitCreate}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") submitCreate();
                      if (event.key === "Escape") {
                        setCreating(null);
                        setNewName("");
                      }
                    }}
                    className="w-full rounded border border-accent bg-canvas px-1.5 py-0.5 text-xs text-ink focus:outline-none"
                  />
                </div>
              )}
              {node.children.map((child) => renderNode(child, depth + 1))}
            </div>
          )}
        </div>
      );
    }

    const file = activeProject.files[node.path];
    const dirty = file ? file.content !== file.savedContent : false;
    const changeKind = changeMap.get(node.path);
    const isActive = activeFilePath === node.path;

    return (
      <div
        key={node.path}
        style={{ paddingLeft: paddingLeft + 14 }}
        className={`group flex h-7 items-center justify-between gap-1 pr-1.5 text-xs transition-colors ${
          isActive
            ? "bg-accent-soft text-ink"
            : "text-ink-secondary hover:bg-surface-hover hover:text-ink"
        }`}
      >
        <button
          type="button"
          onClick={() => dispatch({ type: "OPEN_FILE", path: node.path })}
          className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
        >
          <FileCode2 className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
          <span
            className={`truncate ${
              changeKind === "added"
                ? "text-ok"
                : changeKind === "modified"
                  ? "text-warn"
                  : ""
            }`}
          >
            {node.name}
          </span>
        </button>

        <div className="flex shrink-0 items-center gap-1">
          {dirty && (
            <span
              title="Unsaved changes"
              className="h-1.5 w-1.5 rounded-full bg-accent group-hover:hidden"
            />
          )}
          {changeKind && (
            <span
              className={`font-mono text-[10px] font-semibold group-hover:hidden ${
                changeKind === "added" ? "text-ok" : "text-warn"
              }`}
            >
              {changeKind === "added" ? "A" : "M"}
            </span>
          )}
          <div className="hidden items-center gap-0.5 group-hover:flex">
            <button
              type="button"
              title="Open to side"
              aria-label={`Open ${node.path} to side`}
              onClick={() => dispatch({ type: "OPEN_FILE", path: node.path, group: "secondary" })}
              className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-ink"
            >
              <Columns2 className="h-3 w-3" aria-hidden="true" />
            </button>
            <button
              type="button"
              title="Rename file"
              aria-label={`Rename ${node.path}`}
              onClick={() => {
                setRenaming({ path: node.path, isFolder: false });
                setRenameValue(node.name);
              }}
              className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-ink"
            >
              <Pencil className="h-3 w-3" aria-hidden="true" />
            </button>
            <button
              type="button"
              title="Delete file"
              aria-label={`Delete ${node.path}`}
              onClick={() => setConfirmDelete({ path: node.path, isFolder: false })}
              className="rounded p-0.5 text-ink-muted hover:bg-surface-elevated hover:text-err"
            >
              <Trash2 className="h-3 w-3" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border-subtle px-3">
        <span className="text-[11px] font-semibold tracking-wider text-ink-muted uppercase">
          Explorer
        </span>
        <div className="flex items-center gap-0.5">
          <button
            type="button"
            title="New File"
            aria-label="New File"
            onClick={() => {
              setCreating({ kind: "file", parent: "" });
              setNewName("");
            }}
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            title="New Folder"
            aria-label="New Folder"
            onClick={() => {
              setCreating({ kind: "folder", parent: "" });
              setNewName("");
            }}
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          {activeProject.source === "backend-disk" && (
            <button
              type="button"
              title="Refresh Directory Tree"
              aria-label="Refresh Directory Tree"
              onClick={() => void refreshDiskTree()}
              className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            title="Collapse All Folders"
            aria-label="Collapse All Folders"
            onClick={() => setExpanded(new Set())}
            className="rounded p-1 text-ink-muted transition-colors hover:bg-surface-hover hover:text-ink"
          >
            <ChevronsDownUp className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>

      <div className="flex shrink-0 items-center justify-between border-b border-border-subtle/70 bg-canvas/40 px-3 py-1.5 text-[11px]">
        <span className="truncate font-semibold text-ink">{activeProject.name}</span>
        <button
          type="button"
          onClick={() => void openDiskFolder()}
          className="shrink-0 text-[10px] font-medium text-accent hover:underline"
        >
          Open Folder
        </button>
      </div>

      {confirmDelete && (
        <div className="m-2 rounded-md border border-err/40 bg-err/10 p-2 text-xs text-ink">
          <p className="break-all text-[11px]">
            Delete <span className="font-mono font-semibold">{confirmDelete.path}</span>?
          </p>
          <div className="mt-2 flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                void deleteEntry(confirmDelete.path, confirmDelete.isFolder);
                setConfirmDelete(null);
              }}
              className="rounded bg-err/90 px-2 py-0.5 text-[11px] font-medium text-canvas hover:bg-err"
            >
              Delete
            </button>
            <button
              type="button"
              onClick={() => setConfirmDelete(null)}
              className="rounded border border-border-subtle bg-surface px-2 py-0.5 text-[11px] text-ink-secondary hover:text-ink"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto py-1">
        {creating?.parent === "" && (
          <div className="px-3 py-1">
            <input
              autoFocus
              type="text"
              value={newName}
              placeholder={creating.kind === "file" ? "path/to/file.ts" : "folder-name"}
              onChange={(event) => setNewName(event.target.value)}
              onBlur={submitCreate}
              onKeyDown={(event) => {
                if (event.key === "Enter") submitCreate();
                if (event.key === "Escape") {
                  setCreating(null);
                  setNewName("");
                }
              }}
              className="w-full rounded border border-accent bg-canvas px-2 py-1 text-xs text-ink focus:outline-none"
            />
          </div>
        )}

        {tree.length === 0 ? (
          <div className="px-4 py-6 text-center text-xs text-ink-muted">
            No files in this project yet. Create a file or open a local folder.
          </div>
        ) : (
          tree.map((node) => renderNode(node, 0))
        )}
      </div>
    </div>
  );
}
