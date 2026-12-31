import { inferLanguageFromPath } from "./monaco";
import type { Project, ProjectFile } from "../types/ide";

type FileHandleMap = Map<string, FileSystemFileHandle>;

const projectFileHandles = new Map<string, FileHandleMap>();

const IGNORED_DIRS = new Set([
  "node_modules",
  ".git",
  ".venv",
  "venv",
  "__pycache__",
  "dist",
  "target",
  ".pytest_cache",
]);

const MAX_FILES = 250;
const MAX_FILE_BYTES = 250_000;

interface DirectoryPickerWindow extends Window {
  showDirectoryPicker?: (options?: { mode?: "read" | "readwrite" }) => Promise<FileSystemDirectoryHandle>;
}

export function supportsDirectoryPicker(): boolean {
  return typeof (window as DirectoryPickerWindow).showDirectoryPicker === "function";
}

async function walkDirectory(
  dirHandle: FileSystemDirectoryHandle,
  prefix: string,
  files: Record<string, ProjectFile>,
  folders: Set<string>,
  handles: FileHandleMap,
  counter: { count: number; skipped: number },
): Promise<void> {
  const iterable = dirHandle as unknown as AsyncIterable<[string, FileSystemHandle]>;
  for await (const [name, entry] of iterable) {
    if (counter.count >= MAX_FILES) {
      counter.skipped += 1;
      continue;
    }
    const relPath = prefix ? `${prefix}/${name}` : name;
    if (entry.kind === "directory") {
      if (IGNORED_DIRS.has(name)) continue;
      folders.add(relPath);
      await walkDirectory(
        entry as FileSystemDirectoryHandle,
        relPath,
        files,
        folders,
        handles,
        counter,
      );
    } else if (entry.kind === "file") {
      const fileHandle = entry as FileSystemFileHandle;
      const file = await fileHandle.getFile();
      if (file.size > MAX_FILE_BYTES) {
        counter.skipped += 1;
        continue;
      }
      // Skip likely binary files by checking NUL byte in the first chunk.
      const buffer = await file.arrayBuffer();
      const preview = new Uint8Array(buffer.slice(0, 1024));
      if (preview.includes(0)) {
        counter.skipped += 1;
        continue;
      }
      const text = new TextDecoder("utf-8").decode(buffer);
      files[relPath] = {
        path: relPath,
        content: text,
        savedContent: text,
        baselineContent: text,
        language: inferLanguageFromPath(relPath),
        fromDisk: true,
      };
      handles.set(relPath, fileHandle);
      counter.count += 1;
    }
  }
}

export async function openLocalFolderProject(): Promise<{
  project: Project;
  skipped: number;
} | null> {
  const win = window as DirectoryPickerWindow;
  if (!win.showDirectoryPicker) {
    throw new Error("Directory picker is not supported in this browser. Use Chromium (Edge/Chrome) or create a local workspace project.");
  }

  let dirHandle: FileSystemDirectoryHandle;
  try {
    dirHandle = await win.showDirectoryPicker({ mode: "readwrite" });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      return null;
    }
    throw err;
  }

  const files: Record<string, ProjectFile> = {};
  const folders = new Set<string>();
  const handles: FileHandleMap = new Map();
  const counter = { count: 0, skipped: 0 };

  await walkDirectory(dirHandle, "", files, folders, handles, counter);

  const projectId = `disk-${dirHandle.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${Date.now()}`;
  projectFileHandles.set(projectId, handles);

  return {
    project: {
      id: projectId,
      name: dirHandle.name,
      rootPath: `local-folder://${dirHandle.name}`,
      branch: "local",
      source: "disk-handle",
      files,
      folders: Array.from(folders).sort(),
      commits: [],
    },
    skipped: counter.skipped,
  };
}

export async function writeFileToDisk(
  projectId: string,
  filePath: string,
  content: string,
): Promise<boolean> {
  const handle = projectFileHandles.get(projectId)?.get(filePath);
  if (!handle) return false;
  const writable = await handle.createWritable();
  await writable.write(content);
  await writable.close();
  return true;
}
