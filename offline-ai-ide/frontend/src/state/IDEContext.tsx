import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  type ReactNode,
} from "react";
import { createStarterProjects } from "../data/starterWorkspace";
import { writeFileToDisk } from "../services/fileSystem";
import {
  createWorkspaceFile,
  createWorkspaceFolder,
  deleteWorkspaceEntry,
  FsConflictError,
  getWorkspaceInfo,
  getWorkspaceTree,
  openBackendWorkspace,
  readWorkspaceFile,
  renameWorkspaceEntry,
  statWorkspaceFiles,
  writeWorkspaceFile,
  type FsTreeNode,
} from "../services/fs";
import { inferLanguageFromPath } from "../services/monaco";
import type {
  AgentMode,
  BottomPanelTab,
  Conversation,
  CursorPosition,
  EditorGroupId,
  EditorGroupState,
  EditorPreferences,
  GitChangeKind,
  LeftSidebarTab,
  LogEntry,
  LogLevel,
  PanelLayout,
  ProblemMarker,
  Project,
  RightSidebarTab,
  SettingsTab,
  TaskActivityItem,
  ToolExecutionEntry,
} from "../types/ide";

const STORAGE_KEY = "offline-ai-ide:state:v1";

export interface GitChangeItem {
  path: string;
  kind: GitChangeKind;
  staged: boolean;
  dirty: boolean;
}

interface IDEState {
  projects: Project[];
  activeProjectId: string;
  leftTab: LeftSidebarTab;
  rightTab: RightSidebarTab;
  bottomTab: BottomPanelTab;
  layout: PanelLayout;
  editorPrefs: EditorPreferences;
  selectedModelId: string;
  agentMode: AgentMode;
  activeGroup: EditorGroupId;
  groups: Record<EditorGroupId, EditorGroupState>;
  cursors: Record<EditorGroupId, CursorPosition | null>;
  conversations: Conversation[];
  activeConversationId: string | null;
  logs: LogEntry[];
  problems: ProblemMarker[];
  activities: TaskActivityItem[];
  toolHistory: ToolExecutionEntry[];
  commandPaletteMode: "closed" | "commands" | "files";
  settingsOpen: boolean;
  settingsTab: SettingsTab;
  newProjectOpen: boolean;
  openFolderModalOpen: boolean;
}

type PersistedSlice = Pick<
  IDEState,
  | "projects"
  | "activeProjectId"
  | "leftTab"
  | "rightTab"
  | "bottomTab"
  | "layout"
  | "editorPrefs"
  | "selectedModelId"
  | "agentMode"
  | "activeGroup"
  | "groups"
  | "conversations"
  | "activeConversationId"
>;

function makeId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

function nowIso(): string {
  return new Date().toISOString();
}

function normalizePath(raw: string): string {
  return raw
    .trim()
    .replace(/\\/g, "/")
    .replace(/^\/+|\/+$/g, "")
    .replace(/\/+/g, "/");
}

function parentFoldersOf(filePath: string): string[] {
  const parts = filePath.split("/");
  const folders: string[] = [];
  for (let i = 1; i < parts.length; i += 1) {
    folders.push(parts.slice(0, i).join("/"));
  }
  return folders;
}

const DEFAULT_LAYOUT: PanelLayout = {
  leftOpen: true,
  rightOpen: true,
  bottomOpen: true,
  splitOpen: false,
  leftWidth: 260,
  rightWidth: 340,
  bottomHeight: 210,
  splitRatio: 0.5,
};

const DEFAULT_PREFS: EditorPreferences = {
  fontSize: 13,
  tabSize: 2,
  wordWrap: "off",
  minimap: false,
  lineNumbers: "on",
};

function createInitialState(): IDEState {
  const starterProjects = createStarterProjects();
  const initialProject = starterProjects[0];
  const ts = nowIso();
  const initialConversation: Conversation = {
    id: "conv-welcome",
    title: "Foundation workspace notes",
    projectId: initialProject.id,
    createdAt: ts,
    updatedAt: ts,
    messages: [
      {
        id: "msg-init",
        role: "system",
        content:
          "Connected to local offline backend. Configure an installed Ollama model in Settings -> Models to chat or run Ask, Plan, and Agent workflows.",
        timestamp: ts,
      },
    ],
  };

  let persisted: Partial<PersistedSlice> | null = null;
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (raw) {
      persisted = JSON.parse(raw) as Partial<PersistedSlice>;
    }
  } catch {
    persisted = null;
  }

  const projects =
    persisted?.projects && persisted.projects.length > 0
      ? persisted.projects.filter((p) => p.source === "local-workspace")
      : starterProjects;

  const finalProjects = projects.length > 0 ? projects : starterProjects;
  const activeProjectId = finalProjects.some((p) => p.id === persisted?.activeProjectId)
    ? (persisted?.activeProjectId as string)
    : finalProjects[0].id;

  const activeProj = finalProjects.find((p) => p.id === activeProjectId) ?? finalProjects[0];
  const existingFiles = Object.keys(activeProj.files).filter((p) => !activeProj.files[p].deleted);
  const defaultTab = existingFiles.includes("README.md") ? "README.md" : existingFiles[0] ?? null;

  const groups: Record<EditorGroupId, EditorGroupState> = persisted?.groups
    ? {
        primary: {
          ...persisted.groups.primary,
          tabs: (persisted.groups.primary?.tabs ?? []).filter(
            (p) => activeProj.files[p] && !activeProj.files[p].deleted,
          ),
          activeTab:
            persisted.groups.primary?.activeTab &&
            activeProj.files[persisted.groups.primary.activeTab] &&
            !activeProj.files[persisted.groups.primary.activeTab].deleted
              ? persisted.groups.primary.activeTab
              : defaultTab,
          pendingReveal: null,
        },
        secondary: {
          ...persisted.groups.secondary,
          tabs: (persisted.groups.secondary?.tabs ?? []).filter(
            (p) => activeProj.files[p] && !activeProj.files[p].deleted,
          ),
          activeTab:
            persisted.groups.secondary?.activeTab &&
            activeProj.files[persisted.groups.secondary.activeTab] &&
            !activeProj.files[persisted.groups.secondary.activeTab].deleted
              ? persisted.groups.secondary.activeTab
              : null,
          pendingReveal: null,
        },
      }
    : {
        primary: {
          tabs: defaultTab ? [defaultTab] : [],
          activeTab: defaultTab,
          diffMode: false,
          pendingReveal: null,
        },
        secondary: {
          tabs: [],
          activeTab: null,
          diffMode: false,
          pendingReveal: null,
        },
      };

  const conversations =
    persisted?.conversations && persisted.conversations.length > 0
      ? persisted.conversations
      : [initialConversation];

  const activeConversationId = conversations.some((c) => c.id === persisted?.activeConversationId)
    ? (persisted?.activeConversationId as string)
    : conversations[0].id;

  return {
    projects: finalProjects,
    activeProjectId,
    leftTab: persisted?.leftTab ?? "explorer",
    rightTab: persisted?.rightTab ?? "chat",
    bottomTab: persisted?.bottomTab ?? "terminal",
    layout: { ...DEFAULT_LAYOUT, ...persisted?.layout },
    editorPrefs: { ...DEFAULT_PREFS, ...persisted?.editorPrefs },
    selectedModelId: persisted?.selectedModelId ?? "none",
    agentMode: persisted?.agentMode ?? "ask",
    activeGroup: persisted?.activeGroup ?? "primary",
    groups,
    cursors: { primary: null, secondary: null },
    conversations,
    activeConversationId,
    logs: [
      {
        id: makeId("log"),
        timestamp: ts,
        level: "info",
        source: "ide",
        message: `Workspace initialized with project "${activeProj.name}" (${existingFiles.length} files).`,
      },
    ],
    problems: [],
    activities: [
      {
        id: makeId("act"),
        title: "Workspace ready",
        detail: `Opened ${activeProj.name} in offline UI mode`,
        status: "completed",
        timestamp: ts,
      },
    ],
    toolHistory: [],
    commandPaletteMode: "closed",
    settingsOpen: false,
    settingsTab: "models",
    newProjectOpen: false,
    openFolderModalOpen: false,
  };
}

type Action =
  | { type: "SET_LEFT_TAB"; tab: LeftSidebarTab }
  | { type: "SET_RIGHT_TAB"; tab: RightSidebarTab }
  | { type: "SET_BOTTOM_TAB"; tab: BottomPanelTab }
  | { type: "UPDATE_LAYOUT"; patch: Partial<PanelLayout> }
  | { type: "UPDATE_PREFS"; patch: Partial<EditorPreferences> }
  | { type: "SET_MODEL"; modelId: string }
  | { type: "SET_AGENT_MODE"; mode: AgentMode }
  | { type: "SET_PALETTE"; mode: "closed" | "commands" | "files" }
  | { type: "SET_SETTINGS_OPEN"; open: boolean; tab?: SettingsTab }
  | { type: "SET_SETTINGS_TAB"; tab: SettingsTab }
  | { type: "SET_NEW_PROJECT_OPEN"; open: boolean }
  | { type: "SET_OPEN_FOLDER_MODAL"; open: boolean }
  | {
      type: "SET_DISK_FILE_STATE";
      path: string;
      patch: Partial<Project["files"][string]>;
    }
  | {
      type: "SYNC_BACKEND_TREE";
      projectId: string;
      files: Record<string, Project["files"][string]>;
      folders: string[];
    }
  | { type: "SET_ACTIVE_GROUP"; group: EditorGroupId }
  | { type: "SET_CURSOR"; group: EditorGroupId; pos: CursorPosition | null }
  | {
      type: "OPEN_FILE";
      path: string;
      group?: EditorGroupId;
      diffMode?: boolean;
      reveal?: { line: number; column: number };
    }
  | { type: "CLEAR_REVEAL"; group: EditorGroupId }
  | { type: "CLOSE_TAB"; group: EditorGroupId; path: string }
  | { type: "SET_GROUP_DIFF"; group: EditorGroupId; diffMode: boolean }
  | { type: "TOGGLE_SPLIT" }
  | { type: "UPDATE_FILE_CONTENT"; path: string; content: string }
  | { type: "MARK_FILE_SAVED"; path: string; content: string }
  | { type: "CREATE_FILE"; path: string }
  | { type: "CREATE_FOLDER"; path: string }
  | { type: "RENAME_PATH"; oldPath: string; newPath: string; isFolder: boolean }
  | { type: "DELETE_PATH"; path: string; isFolder: boolean }
  | { type: "TOGGLE_STAGE"; path: string }
  | { type: "STAGE_ALL" }
  | { type: "UNSTAGE_ALL" }
  | { type: "DISCARD_FILE"; path: string }
  | { type: "COMMIT_STAGED"; message: string }
  | { type: "ADD_PROJECT"; project: Project; activate?: boolean }
  | { type: "SWITCH_PROJECT"; projectId: string }
  | { type: "NEW_CONVERSATION"; title?: string }
  | { type: "SELECT_CONVERSATION"; id: string }
  | { type: "RENAME_CONVERSATION"; id: string; title: string }
  | { type: "DELETE_CONVERSATION"; id: string }
  | { type: "SUBMIT_CHAT_MESSAGE"; content: string; attachedFile: string | null }
  | {
      type: "START_MODEL_CHAT";
      userContent: string;
      attachedFile: string | null;
      attachedFiles?: string[];
      model: string | null;
      assistantMessageId: string;
    }
  | {
      type: "UPDATE_ASSISTANT_MESSAGE";
      messageId: string;
      content?: string;
      appendDelta?: string;
      status?: "loading" | "streaming" | "done" | "error";
      contextSources?: Array<{
        kind: string;
        label: string;
        path: string | null;
        chars: number;
        truncated: boolean;
      }>;
      contextChars?: number;
      tokensPerSec?: number;
      durationMs?: number;
      error?: string;
    }
  | { type: "ADD_LOG"; level: LogLevel; source: string; message: string }
  | { type: "CLEAR_LOGS" }
  | { type: "SET_PROBLEMS"; markers: ProblemMarker[] }
  | { type: "ADD_ACTIVITY"; item: Omit<TaskActivityItem, "id" | "timestamp"> }
  | { type: "ADD_TOOL_RUN"; entry: Omit<ToolExecutionEntry, "id" | "timestamp"> };

function updateActiveProject(state: IDEState, updater: (project: Project) => Project): Project[] {
  return state.projects.map((p) => (p.id === state.activeProjectId ? updater(p) : p));
}

function appendLog(
  logs: LogEntry[],
  level: LogLevel,
  source: string,
  message: string,
): LogEntry[] {
  const next: LogEntry = { id: makeId("log"), timestamp: nowIso(), level, source, message };
  return [...logs.slice(-299), next];
}

function appendActivity(
  activities: TaskActivityItem[],
  title: string,
  detail: string,
  status: TaskActivityItem["status"] = "completed",
): TaskActivityItem[] {
  const next: TaskActivityItem = {
    id: makeId("act"),
    title,
    detail,
    status,
    timestamp: nowIso(),
  };
  return [next, ...activities.slice(0, 79)];
}

function appendTool(
  history: ToolExecutionEntry[],
  tool: string,
  target: string,
  status: ToolExecutionEntry["status"],
  durationMs = 0,
): ToolExecutionEntry[] {
  const next: ToolExecutionEntry = {
    id: makeId("tool"),
    tool,
    target,
    status,
    durationMs,
    timestamp: nowIso(),
  };
  return [next, ...history.slice(0, 99)];
}

function computeGitChanges(project: Project): GitChangeItem[] {
  const changes: GitChangeItem[] = [];
  for (const file of Object.values(project.files)) {
    const dirty = !file.deleted && file.content !== file.savedContent;
    if (file.deleted && file.baselineContent !== null) {
      changes.push({ path: file.path, kind: "deleted", staged: Boolean(file.staged), dirty: false });
    } else if (!file.deleted && file.baselineContent === null) {
      changes.push({ path: file.path, kind: "added", staged: Boolean(file.staged), dirty });
    } else if (!file.deleted && file.baselineContent !== null && file.content !== file.baselineContent) {
      changes.push({ path: file.path, kind: "modified", staged: Boolean(file.staged), dirty });
    }
  }
  return changes.sort((a, b) => a.path.localeCompare(b.path));
}

function reducer(state: IDEState, action: Action): IDEState {
  switch (action.type) {
    case "SET_LEFT_TAB":
      return {
        ...state,
        leftTab: action.tab,
        layout: { ...state.layout, leftOpen: true },
      };
    case "SET_RIGHT_TAB":
      return {
        ...state,
        rightTab: action.tab,
        layout: { ...state.layout, rightOpen: true },
      };
    case "SET_BOTTOM_TAB":
      return {
        ...state,
        bottomTab: action.tab,
        layout: { ...state.layout, bottomOpen: true },
      };
    case "UPDATE_LAYOUT":
      return { ...state, layout: { ...state.layout, ...action.patch } };
    case "UPDATE_PREFS":
      return { ...state, editorPrefs: { ...state.editorPrefs, ...action.patch } };
    case "SET_MODEL":
      return {
        ...state,
        selectedModelId: action.modelId,
        logs: appendLog(state.logs, "info", "models", `Selected model profile: ${action.modelId}`),
      };
    case "SET_AGENT_MODE":
      return {
        ...state,
        agentMode: action.mode,
        logs: appendLog(state.logs, "info", "agent", `Agent mode switched to ${action.mode.toUpperCase()}.`),
      };
    case "SET_PALETTE":
      return { ...state, commandPaletteMode: action.mode };
    case "SET_SETTINGS_OPEN":
      return {
        ...state,
        settingsOpen: action.open,
        settingsTab: action.tab ?? state.settingsTab,
      };
    case "SET_SETTINGS_TAB":
      return { ...state, settingsTab: action.tab };
    case "SET_NEW_PROJECT_OPEN":
      return { ...state, newProjectOpen: action.open };
    case "SET_OPEN_FOLDER_MODAL":
      return { ...state, openFolderModalOpen: action.open };
    case "SET_DISK_FILE_STATE":
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const existing = proj.files[action.path];
          if (!existing) return proj;
          return {
            ...proj,
            files: {
              ...proj.files,
              [action.path]: { ...existing, ...action.patch },
            },
          };
        }),
      };
    case "SYNC_BACKEND_TREE":
      return {
        ...state,
        projects: state.projects.map((proj) => {
          if (proj.id !== action.projectId) return proj;
          const mergedFiles: Record<string, Project["files"][string]> = {};
          for (const [p, nodeFile] of Object.entries(action.files)) {
            const prev = proj.files[p];
            if (prev && prev.loaded) {
              mergedFiles[p] = prev;
            } else {
              mergedFiles[p] = nodeFile;
            }
          }
          return { ...proj, files: mergedFiles, folders: action.folders };
        }),
      };
    case "SET_ACTIVE_GROUP":
      return { ...state, activeGroup: action.group };
    case "SET_CURSOR":
      return {
        ...state,
        cursors: { ...state.cursors, [action.group]: action.pos },
      };
    case "OPEN_FILE": {
      const targetGroup: EditorGroupId = action.group ?? state.activeGroup;
      const shouldOpenSplit = targetGroup === "secondary" && !state.layout.splitOpen;
      const grp = state.groups[targetGroup];
      const nextTabs = grp.tabs.includes(action.path) ? grp.tabs : [...grp.tabs, action.path];
      return {
        ...state,
        activeGroup: targetGroup,
        layout: shouldOpenSplit ? { ...state.layout, splitOpen: true } : state.layout,
        groups: {
          ...state.groups,
          [targetGroup]: {
            ...grp,
            tabs: nextTabs,
            activeTab: action.path,
            diffMode: action.diffMode ?? (grp.activeTab === action.path ? grp.diffMode : false),
            pendingReveal: action.reveal
              ? { path: action.path, ...action.reveal, nonce: Date.now() }
              : null,
          },
        },
      };
    }
    case "CLEAR_REVEAL":
      return {
        ...state,
        groups: {
          ...state.groups,
          [action.group]: { ...state.groups[action.group], pendingReveal: null },
        },
      };
    case "CLOSE_TAB": {
      const grp = state.groups[action.group];
      const idx = grp.tabs.indexOf(action.path);
      if (idx === -1) return state;
      const nextTabs = grp.tabs.filter((t) => t !== action.path);
      const nextActive =
        grp.activeTab === action.path
          ? nextTabs[Math.min(idx, nextTabs.length - 1)] ?? null
          : grp.activeTab;
      const shouldCloseSplit = action.group === "secondary" && nextTabs.length === 0;
      return {
        ...state,
        activeGroup: shouldCloseSplit ? "primary" : state.activeGroup,
        layout: shouldCloseSplit ? { ...state.layout, splitOpen: false } : state.layout,
        groups: {
          ...state.groups,
          [action.group]: {
            ...grp,
            tabs: nextTabs,
            activeTab: nextActive,
            diffMode: nextActive ? grp.diffMode : false,
          },
        },
      };
    }
    case "SET_GROUP_DIFF":
      return {
        ...state,
        groups: {
          ...state.groups,
          [action.group]: { ...state.groups[action.group], diffMode: action.diffMode },
        },
      };
    case "TOGGLE_SPLIT": {
      if (state.layout.splitOpen) {
        return {
          ...state,
          activeGroup: "primary",
          layout: { ...state.layout, splitOpen: false },
        };
      }
      const primaryActive = state.groups.primary.activeTab;
      const secondaryTabs =
        state.groups.secondary.tabs.length > 0
          ? state.groups.secondary.tabs
          : primaryActive
            ? [primaryActive]
            : [];
      const secondaryActive = state.groups.secondary.activeTab ?? secondaryTabs[0] ?? null;
      return {
        ...state,
        activeGroup: "secondary",
        layout: { ...state.layout, splitOpen: true },
        groups: {
          ...state.groups,
          secondary: {
            ...state.groups.secondary,
            tabs: secondaryTabs,
            activeTab: secondaryActive,
          },
        },
      };
    }
    case "UPDATE_FILE_CONTENT": {
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const existing = proj.files[action.path];
          if (!existing || existing.content === action.content) return proj;
          return {
            ...proj,
            files: {
              ...proj.files,
              [action.path]: { ...existing, content: action.content },
            },
          };
        }),
      };
    }
    case "MARK_FILE_SAVED": {
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const existing = proj.files[action.path];
          if (!existing) return proj;
          return {
            ...proj,
            files: {
              ...proj.files,
              [action.path]: { ...existing, content: action.content, savedContent: action.content },
            },
          };
        }),
        logs: appendLog(state.logs, "info", "editor", `Saved ${action.path}.`),
        activities: appendActivity(state.activities, "File saved", action.path, "completed"),
        toolHistory: appendTool(state.toolHistory, "editor.save", action.path, "ok", 2),
      };
    }
    case "CREATE_FILE": {
      const normalized = normalizePath(action.path);
      if (!normalized) return state;
      const activeProj = state.projects.find((p) => p.id === state.activeProjectId);
      if (activeProj?.files[normalized] && !activeProj.files[normalized].deleted) {
        return {
          ...state,
          logs: appendLog(state.logs, "warn", "explorer", `File already exists: ${normalized}`),
        };
      }
      const projects = updateActiveProject(state, (proj) => {
        const folders = new Set([...proj.folders, ...parentFoldersOf(normalized)]);
        return {
          ...proj,
          folders: Array.from(folders).sort(),
          files: {
            ...proj.files,
            [normalized]: {
              path: normalized,
              content: "",
              savedContent: "",
              baselineContent: proj.files[normalized]?.baselineContent ?? null,
              language: inferLanguageFromPath(normalized),
              deleted: false,
              staged: false,
              fromDisk: false,
            },
          },
        };
      });
      const grp = state.groups[state.activeGroup];
      return {
        ...state,
        projects,
        groups: {
          ...state.groups,
          [state.activeGroup]: {
            ...grp,
            tabs: grp.tabs.includes(normalized) ? grp.tabs : [...grp.tabs, normalized],
            activeTab: normalized,
            diffMode: false,
          },
        },
        logs: appendLog(state.logs, "info", "explorer", `Created file ${normalized}.`),
        activities: appendActivity(state.activities, "File created", normalized, "completed"),
        toolHistory: appendTool(state.toolHistory, "workspace.createFile", normalized, "ok", 1),
      };
    }
    case "CREATE_FOLDER": {
      const normalized = normalizePath(action.path);
      if (!normalized) return state;
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const folders = new Set([...proj.folders, ...parentFoldersOf(normalized), normalized]);
          return { ...proj, folders: Array.from(folders).sort() };
        }),
        logs: appendLog(state.logs, "info", "explorer", `Created folder ${normalized}/`),
        toolHistory: appendTool(state.toolHistory, "workspace.createFolder", normalized, "ok", 1),
      };
    }
    case "RENAME_PATH": {
      const oldP = normalizePath(action.oldPath);
      const newP = normalizePath(action.newPath);
      if (!oldP || !newP || oldP === newP) return state;

      const projects = updateActiveProject(state, (proj) => {
        const nextFiles = { ...proj.files };
        const nextFolders = new Set(proj.folders);

        if (action.isFolder) {
          const prefix = `${oldP}/`;
          for (const folder of proj.folders) {
            if (folder === oldP) {
              nextFolders.delete(folder);
              nextFolders.add(newP);
            } else if (folder.startsWith(prefix)) {
              nextFolders.delete(folder);
              nextFolders.add(`${newP}/${folder.slice(prefix.length)}`);
            }
          }
          for (const [path, file] of Object.entries(proj.files)) {
            if (path.startsWith(prefix)) {
              const target = `${newP}/${path.slice(prefix.length)}`;
              if (file.baselineContent !== null) {
                nextFiles[path] = { ...file, deleted: true, staged: false };
              } else {
                delete nextFiles[path];
              }
              nextFiles[target] = {
                ...file,
                path: target,
                language: inferLanguageFromPath(target),
                baselineContent: null,
                deleted: false,
                staged: false,
              };
            }
          }
        } else {
          const existing = proj.files[oldP];
          if (!existing) return proj;
          if (existing.baselineContent !== null) {
            nextFiles[oldP] = { ...existing, deleted: true, staged: false };
          } else {
            delete nextFiles[oldP];
          }
          nextFiles[newP] = {
            ...existing,
            path: newP,
            language: inferLanguageFromPath(newP),
            baselineContent: null,
            deleted: false,
            staged: false,
          };
          for (const f of parentFoldersOf(newP)) nextFolders.add(f);
        }

        return { ...proj, files: nextFiles, folders: Array.from(nextFolders).sort() };
      });

      const remapPath = (p: string) => {
        if (action.isFolder && p.startsWith(`${oldP}/`)) {
          return `${newP}/${p.slice(oldP.length + 1)}`;
        }
        return p === oldP ? newP : p;
      };

      const remapGroup = (grp: EditorGroupState): EditorGroupState => ({
        ...grp,
        tabs: grp.tabs.map(remapPath),
        activeTab: grp.activeTab ? remapPath(grp.activeTab) : null,
      });

      return {
        ...state,
        projects,
        groups: {
          primary: remapGroup(state.groups.primary),
          secondary: remapGroup(state.groups.secondary),
        },
        logs: appendLog(state.logs, "info", "explorer", `Renamed ${oldP} -> ${newP}.`),
        toolHistory: appendTool(state.toolHistory, "workspace.rename", `${oldP} -> ${newP}`, "ok", 1),
      };
    }
    case "DELETE_PATH": {
      const target = normalizePath(action.path);
      if (!target) return state;
      const prefix = `${target}/`;

      const projects = updateActiveProject(state, (proj) => {
        const nextFiles = { ...proj.files };
        const nextFolders = proj.folders.filter(
          (f) => !(f === target || (action.isFolder && f.startsWith(prefix))),
        );
        for (const [path, file] of Object.entries(proj.files)) {
          const matches = action.isFolder ? path.startsWith(prefix) : path === target;
          if (!matches) continue;
          if (file.baselineContent !== null) {
            nextFiles[path] = { ...file, deleted: true, staged: false };
          } else {
            delete nextFiles[path];
          }
        }
        return { ...proj, files: nextFiles, folders: nextFolders };
      });

      const isRemoved = (p: string) => (action.isFolder ? p.startsWith(prefix) : p === target);
      const pruneGroup = (grp: EditorGroupState): EditorGroupState => {
        const nextTabs = grp.tabs.filter((t) => !isRemoved(t));
        const nextActive =
          grp.activeTab && isRemoved(grp.activeTab) ? nextTabs[0] ?? null : grp.activeTab;
        return { ...grp, tabs: nextTabs, activeTab: nextActive };
      };

      return {
        ...state,
        projects,
        groups: {
          primary: pruneGroup(state.groups.primary),
          secondary: pruneGroup(state.groups.secondary),
        },
        logs: appendLog(state.logs, "warn", "explorer", `Deleted ${target}.`),
        activities: appendActivity(state.activities, "Deleted path", target, "completed"),
        toolHistory: appendTool(state.toolHistory, "workspace.delete", target, "ok", 1),
      };
    }
    case "TOGGLE_STAGE":
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const f = proj.files[action.path];
          if (!f) return proj;
          return {
            ...proj,
            files: { ...proj.files, [action.path]: { ...f, staged: !f.staged } },
          };
        }),
      };
    case "STAGE_ALL":
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const changes = computeGitChanges(proj);
          const nextFiles = { ...proj.files };
          for (const ch of changes) {
            nextFiles[ch.path] = { ...nextFiles[ch.path], staged: true };
          }
          return { ...proj, files: nextFiles };
        }),
      };
    case "UNSTAGE_ALL":
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const nextFiles = { ...proj.files };
          for (const [p, f] of Object.entries(nextFiles)) {
            if (f.staged) nextFiles[p] = { ...f, staged: false };
          }
          return { ...proj, files: nextFiles };
        }),
      };
    case "DISCARD_FILE":
      return {
        ...state,
        projects: updateActiveProject(state, (proj) => {
          const f = proj.files[action.path];
          if (!f) return proj;
          const nextFiles = { ...proj.files };
          if (f.baselineContent === null) {
            delete nextFiles[action.path];
          } else {
            nextFiles[action.path] = {
              ...f,
              content: f.baselineContent,
              savedContent: f.baselineContent,
              deleted: false,
              staged: false,
            };
          }
          return { ...proj, files: nextFiles };
        }),
        logs: appendLog(state.logs, "info", "git", `Discarded changes in ${action.path}.`),
        toolHistory: appendTool(state.toolHistory, "git.discard", action.path, "ok", 1),
      };
    case "COMMIT_STAGED": {
      const msg = action.message.trim();
      if (!msg) return state;
      let committedCount = 0;
      const projects = updateActiveProject(state, (proj) => {
        const changes = computeGitChanges(proj).filter((c) => c.staged);
        if (changes.length === 0) return proj;
        committedCount = changes.length;
        const nextFiles = { ...proj.files };
        for (const ch of changes) {
          const f = nextFiles[ch.path];
          if (!f) continue;
          if (f.deleted) {
            delete nextFiles[ch.path];
          } else {
            nextFiles[ch.path] = {
              ...f,
              savedContent: f.content,
              baselineContent: f.content,
              staged: false,
            };
          }
        }
        return {
          ...proj,
          files: nextFiles,
          commits: [
            {
              id: Math.random().toString(16).slice(2, 9),
              message: msg,
              timestamp: nowIso(),
              filesChanged: committedCount,
            },
            ...proj.commits.slice(0, 29),
          ],
        };
      });
      if (committedCount === 0) return state;
      return {
        ...state,
        projects,
        logs: appendLog(
          state.logs,
          "info",
          "git",
          `Recorded local commit "${msg}" (${committedCount} file${committedCount === 1 ? "" : "s"}).`,
        ),
        activities: appendActivity(
          state.activities,
          "Local commit created",
          `${msg} (${committedCount} files)`,
          "completed",
        ),
        toolHistory: appendTool(state.toolHistory, "git.commit", msg, "ok", 3),
      };
    }
    case "ADD_PROJECT": {
      const exists = state.projects.some((p) => p.id === action.project.id);
      const nextProjects = exists
        ? state.projects.map((p) => (p.id === action.project.id ? action.project : p))
        : [...state.projects, action.project];
      if (!action.activate) {
        return {
          ...state,
          projects: nextProjects,
          logs: appendLog(state.logs, "info", "workspace", `Added project "${action.project.name}".`),
        };
      }
      const firstFile = Object.keys(action.project.files)[0] ?? null;
      return {
        ...state,
        projects: nextProjects,
        activeProjectId: action.project.id,
        activeGroup: "primary",
        groups: {
          primary: { tabs: firstFile ? [firstFile] : [], activeTab: firstFile, diffMode: false, pendingReveal: null },
          secondary: { tabs: [], activeTab: null, diffMode: false, pendingReveal: null },
        },
        problems: [],
        logs: appendLog(
          state.logs,
          "info",
          "workspace",
          `Opened project "${action.project.name}" (${Object.keys(action.project.files).length} files).`,
        ),
        activities: appendActivity(
          state.activities,
          "Project opened",
          action.project.name,
          "completed",
        ),
        toolHistory: appendTool(
          state.toolHistory,
          "workspace.openProject",
          action.project.name,
          "ok",
          4,
        ),
      };
    }
    case "SWITCH_PROJECT": {
      if (action.projectId === state.activeProjectId) return state;
      const target = state.projects.find((p) => p.id === action.projectId);
      if (!target) return state;
      const firstFile =
        Object.keys(target.files).find((p) => !target.files[p].deleted) ?? null;
      return {
        ...state,
        activeProjectId: target.id,
        activeGroup: "primary",
        groups: {
          primary: { tabs: firstFile ? [firstFile] : [], activeTab: firstFile, diffMode: false, pendingReveal: null },
          secondary: { tabs: [], activeTab: null, diffMode: false, pendingReveal: null },
        },
        problems: [],
        logs: appendLog(state.logs, "info", "workspace", `Switched project to "${target.name}".`),
        activities: appendActivity(state.activities, "Switched project", target.name, "completed"),
      };
    }
    case "NEW_CONVERSATION": {
      const ts = nowIso();
      const conv: Conversation = {
        id: makeId("conv"),
        title: action.title?.trim() || "New conversation",
        projectId: state.activeProjectId,
        createdAt: ts,
        updatedAt: ts,
        messages: [],
      };
      return {
        ...state,
        conversations: [conv, ...state.conversations],
        activeConversationId: conv.id,
        rightTab: "chat",
        layout: { ...state.layout, rightOpen: true },
        logs: appendLog(state.logs, "info", "chat", `Started conversation "${conv.title}".`),
      };
    }
    case "SELECT_CONVERSATION":
      return {
        ...state,
        activeConversationId: action.id,
        rightTab: "chat",
        layout: { ...state.layout, rightOpen: true },
      };
    case "RENAME_CONVERSATION":
      return {
        ...state,
        conversations: state.conversations.map((c) =>
          c.id === action.id ? { ...c, title: action.title.trim() || c.title, updatedAt: nowIso() } : c,
        ),
      };
    case "DELETE_CONVERSATION": {
      const remaining = state.conversations.filter((c) => c.id !== action.id);
      const nextActive =
        state.activeConversationId === action.id
          ? remaining[0]?.id ?? null
          : state.activeConversationId;
      return {
        ...state,
        conversations: remaining,
        activeConversationId: nextActive,
      };
    }
    case "START_MODEL_CHAT": {
      const text = action.userContent.trim();
      if (!text) return state;
      const ts = nowIso();
      const userMsg = {
        id: makeId("msg"),
        role: "user" as const,
        content: text,
        timestamp: ts,
        mode: state.agentMode,
        model: action.model ?? state.selectedModelId,
        attachedFile: action.attachedFile,
        attachedFiles: action.attachedFiles,
      };
      const assistantMsg = {
        id: action.assistantMessageId,
        role: "assistant" as const,
        content: "",
        timestamp: ts,
        mode: state.agentMode,
        model: action.model ?? undefined,
        status: "loading" as const,
      };

      let nextConversations = state.conversations;
      let targetId = state.activeConversationId;
      if (!targetId || !state.conversations.some((c) => c.id === targetId)) {
        const autoTitle = text.length > 40 ? `${text.slice(0, 40)}...` : text;
        const created: Conversation = {
          id: makeId("conv"),
          title: autoTitle,
          projectId: state.activeProjectId,
          createdAt: ts,
          updatedAt: ts,
          messages: [userMsg, assistantMsg],
        };
        targetId = created.id;
        nextConversations = [created, ...state.conversations];
      } else {
        nextConversations = state.conversations.map((c) => {
          if (c.id !== targetId) return c;
          const shouldRetitle = c.title === "New conversation" && c.messages.length === 0;
          return {
            ...c,
            title: shouldRetitle ? (text.length > 40 ? `${text.slice(0, 40)}...` : text) : c.title,
            updatedAt: ts,
            messages: [...c.messages, userMsg, assistantMsg],
          };
        });
      }

      return {
        ...state,
        conversations: nextConversations,
        activeConversationId: targetId,
        activities: appendActivity(
          state.activities,
          "Generating response",
          `${action.model ?? "No model"} · ${text.slice(0, 48)}`,
          "waiting",
        ),
      };
    }
    case "UPDATE_ASSISTANT_MESSAGE": {
      return {
        ...state,
        conversations: state.conversations.map((conv) => {
          if (!conv.messages.some((m) => m.id === action.messageId)) return conv;
          return {
            ...conv,
            updatedAt: nowIso(),
            messages: conv.messages.map((msg) => {
              if (msg.id !== action.messageId) return msg;
              const nextContent =
                action.appendDelta !== undefined
                  ? msg.content + action.appendDelta
                  : action.content !== undefined
                    ? action.content
                    : msg.content;
              return {
                ...msg,
                content: nextContent,
                status: action.status ?? msg.status,
                contextSources: action.contextSources ?? msg.contextSources,
                contextChars: action.contextChars ?? msg.contextChars,
                tokensPerSec: action.tokensPerSec ?? msg.tokensPerSec,
                durationMs: action.durationMs ?? msg.durationMs,
                error: action.error ?? msg.error,
              };
            }),
          };
        }),
      };
    }
    case "SUBMIT_CHAT_MESSAGE": {
      const text = action.content.trim();
      if (!text) return state;
      const ts = nowIso();
      const userMsg = {
        id: makeId("msg"),
        role: "user" as const,
        content: text,
        timestamp: ts,
        mode: state.agentMode,
        model: state.selectedModelId,
        attachedFile: action.attachedFile,
      };
      const noticeMsg = {
        id: makeId("msg"),
        role: "system" as const,
        content:
          "Message recorded locally. Connect to Ollama in Settings -> Models to generate live responses.",
        timestamp: ts,
      };

      let nextConversations = state.conversations;
      let targetId = state.activeConversationId;
      if (!targetId || !state.conversations.some((c) => c.id === targetId)) {
        const autoTitle = text.length > 40 ? `${text.slice(0, 40)}...` : text;
        const created: Conversation = {
          id: makeId("conv"),
          title: autoTitle,
          projectId: state.activeProjectId,
          createdAt: ts,
          updatedAt: ts,
          messages: [userMsg, noticeMsg],
        };
        targetId = created.id;
        nextConversations = [created, ...state.conversations];
      } else {
        nextConversations = state.conversations.map((c) => {
          if (c.id !== targetId) return c;
          const shouldRetitle =
            c.title === "New conversation" && c.messages.length === 0;
          return {
            ...c,
            title: shouldRetitle ? (text.length > 40 ? `${text.slice(0, 40)}...` : text) : c.title,
            updatedAt: ts,
            messages: [...c.messages, userMsg, noticeMsg],
          };
        });
      }

      return {
        ...state,
        conversations: nextConversations,
        activeConversationId: targetId,
        logs: appendLog(
          state.logs,
          "warn",
          "agent",
          `Chat prompt saved (${state.agentMode} mode); waiting for local Ollama connection.`,
        ),
        activities: appendActivity(
          state.activities,
          "Prompt queued (agent offline)",
          `${state.agentMode.toUpperCase()} · ${text.slice(0, 48)}`,
          "waiting",
        ),
        toolHistory: appendTool(
          state.toolHistory,
          "agent.invoke",
          `${state.agentMode} (${state.selectedModelId})`,
          "unavailable",
          0,
        ),
      };
    }
    case "ADD_LOG":
      return {
        ...state,
        logs: appendLog(state.logs, action.level, action.source, action.message),
      };
    case "CLEAR_LOGS":
      return { ...state, logs: [] };
    case "SET_PROBLEMS":
      return { ...state, problems: action.markers };
    case "ADD_ACTIVITY":
      return {
        ...state,
        activities: appendActivity(
          state.activities,
          action.item.title,
          action.item.detail,
          action.item.status,
        ),
      };
    case "ADD_TOOL_RUN":
      return {
        ...state,
        toolHistory: appendTool(
          state.toolHistory,
          action.entry.tool,
          action.entry.target,
          action.entry.status,
          action.entry.durationMs,
        ),
      };
    default:
      return state;
  }
}

function flattenFsTree(nodes: FsTreeNode[]): {
  files: Record<string, Project["files"][string]>;
  folders: string[];
} {
  const files: Record<string, Project["files"][string]> = {};
  const folders: string[] = [];

  const visit = (items: FsTreeNode[]) => {
    for (const node of items) {
      if (node.type === "folder") {
        folders.push(node.path);
        if (node.children) visit(node.children);
      } else {
        files[node.path] = {
          path: node.path,
          content: "",
          savedContent: "",
          baselineContent: null,
          language: inferLanguageFromPath(node.path),
          fromDisk: true,
          loaded: false,
          loading: false,
          loadError: null,
          mtimeNs: node.mtime_ns ?? null,
          externallyModified: false,
          externalDeleted: false,
        };
      }
    }
  };

  visit(nodes);
  return { files, folders: folders.sort() };
}

interface IDEContextValue {
  state: IDEState;
  activeProject: Project;
  gitChanges: GitChangeItem[];
  activeConversation: Conversation | null;
  dispatch: React.Dispatch<Action>;
  saveActiveFile: (group?: EditorGroupId, force?: boolean) => Promise<void>;
  openDiskFolder: () => Promise<void>;
  openBackendDirectory: (absPath: string) => Promise<void>;
  refreshDiskTree: () => Promise<void>;
  loadDiskFile: (path: string, forceReload?: boolean) => Promise<void>;
  createEntry: (kind: "file" | "folder", path: string) => Promise<void>;
  renameEntry: (oldPath: string, newPath: string, isFolder: boolean) => Promise<void>;
  deleteEntry: (path: string, isFolder: boolean) => Promise<void>;
  createBlankProject: (name: string) => void;
}

const IDEContext = createContext<IDEContextValue | null>(null);

export function IDEProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, undefined, createInitialState);

  const activeProject = useMemo(
    () => state.projects.find((p) => p.id === state.activeProjectId) ?? state.projects[0],
    [state.projects, state.activeProjectId],
  );

  const gitChanges = useMemo(() => computeGitChanges(activeProject), [activeProject]);

  const activeConversation = useMemo(
    () => state.conversations.find((c) => c.id === state.activeConversationId) ?? null,
    [state.conversations, state.activeConversationId],
  );

  useEffect(() => {
    const timer = window.setTimeout(() => {
      try {
        const persisted: PersistedSlice = {
          projects: state.projects.filter((p) => p.source === "local-workspace"),
          activeProjectId:
            activeProject.source === "local-workspace"
              ? state.activeProjectId
              : state.projects.find((p) => p.source === "local-workspace")?.id ??
                state.activeProjectId,
          leftTab: state.leftTab,
          rightTab: state.rightTab,
          bottomTab: state.bottomTab,
          layout: state.layout,
          editorPrefs: state.editorPrefs,
          selectedModelId: state.selectedModelId,
          agentMode: state.agentMode,
          activeGroup: state.activeGroup,
          groups: state.groups,
          conversations: state.conversations,
          activeConversationId: state.activeConversationId,
        };
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(persisted));
      } catch {
        // Ignore storage quota or private-mode errors gracefully.
      }
    }, 300);
    return () => window.clearTimeout(timer);
  }, [
    state.projects,
    state.activeProjectId,
    state.leftTab,
    state.rightTab,
    state.bottomTab,
    state.layout,
    state.editorPrefs,
    state.selectedModelId,
    state.agentMode,
    state.activeGroup,
    state.groups,
    state.conversations,
    state.activeConversationId,
    activeProject.source,
  ]);

  const openBackendDirectory = useCallback(async (absPath: string) => {
    const info = await openBackendWorkspace(absPath);
    if (!info.open || !info.root_path || !info.name) {
      throw new Error("Backend failed to open the selected directory.");
    }
    const treeResp = await getWorkspaceTree();
    const { files, folders } = flattenFsTree(treeResp.tree);
    const projectId = `fs-${info.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
    const project: Project = {
      id: projectId,
      name: info.name,
      rootPath: info.root_path,
      branch: "disk",
      source: "backend-disk",
      files,
      folders,
      commits: [],
    };
    dispatch({ type: "ADD_PROJECT", project, activate: true });
    if (treeResp.truncated) {
      dispatch({
        type: "ADD_LOG",
        level: "warn",
        source: "fs",
        message: `Directory tree truncated at ${treeResp.entry_count} entries.`,
      });
    }
  }, []);

  // Auto-restore the active backend disk workspace stored in SQLite on startup.
  useEffect(() => {
    let cancelled = false;
    void getWorkspaceInfo()
      .then((info) => {
        if (cancelled || !info.open || !info.root_path) return;
        return openBackendDirectory(info.root_path);
      })
      .catch(() => {
        // Backend may be offline on initial render; ignore cleanly.
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const refreshDiskTree = useCallback(async () => {
    if (activeProject.source !== "backend-disk") return;
    try {
      const treeResp = await getWorkspaceTree();
      const { files, folders } = flattenFsTree(treeResp.tree);
      dispatch({
        type: "SYNC_BACKEND_TREE",
        projectId: activeProject.id,
        files,
        folders,
      });
    } catch (err) {
      dispatch({
        type: "ADD_LOG",
        level: "error",
        source: "fs",
        message: err instanceof Error ? err.message : "Failed to refresh directory tree.",
      });
    }
  }, [activeProject.id, activeProject.source]);

  const loadDiskFile = useCallback(
    async (path: string, forceReload = false) => {
      if (activeProject.source !== "backend-disk") return;
      const existing = activeProject.files[path];
      if (!existing) return;
      if (existing.loaded && !forceReload) return;
      if (existing.loading) return;

      dispatch({
        type: "SET_DISK_FILE_STATE",
        path,
        patch: { loading: true, loadError: null },
      });

      try {
        const data = await readWorkspaceFile(path);
        dispatch({
          type: "SET_DISK_FILE_STATE",
          path,
          patch: {
            content: data.content,
            savedContent: data.content,
            baselineContent: data.content,
            encoding: data.encoding,
            mtimeNs: data.mtime_ns,
            sha256: data.sha256,
            readonly: data.readonly,
            loaded: true,
            loading: false,
            loadError: null,
            externallyModified: false,
            externalDeleted: false,
          },
        });
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to read file from disk.";
        dispatch({
          type: "SET_DISK_FILE_STATE",
          path,
          patch: { loading: false, loadError: msg },
        });
        dispatch({ type: "ADD_LOG", level: "error", source: "fs", message: `${path}: ${msg}` });
      }
    },
    [activeProject.source, activeProject.files],
  );

  // Automatically lazy-load any active tab in a backend-disk project.
  useEffect(() => {
    if (activeProject.source !== "backend-disk") return;
    const activePaths = new Set<string>();
    if (state.groups.primary.activeTab) activePaths.add(state.groups.primary.activeTab);
    if (state.groups.secondary.activeTab) activePaths.add(state.groups.secondary.activeTab);

    for (const p of activePaths) {
      const f = activeProject.files[p];
      if (f && !f.loaded && !f.loading && !f.loadError) {
        void loadDiskFile(p);
      }
    }
  }, [
    activeProject.source,
    activeProject.files,
    state.groups.primary.activeTab,
    state.groups.secondary.activeTab,
    loadDiskFile,
  ]);

  // Poll disk metadata for open tabs to detect external modifications on disk.
  useEffect(() => {
    if (activeProject.source !== "backend-disk") return;

    const checkStats = async () => {
      const openPaths = Array.from(
        new Set([...state.groups.primary.tabs, ...state.groups.secondary.tabs]),
      ).filter((p) => activeProject.files[p]?.loaded);
      if (openPaths.length === 0) return;

      try {
        const stats = await statWorkspaceFiles(openPaths);
        for (const p of openPaths) {
          const st = stats[p];
          const local = activeProject.files[p];
          if (!st || !local) continue;

          if (!st.exists && !local.externalDeleted) {
            dispatch({
              type: "SET_DISK_FILE_STATE",
              path: p,
              patch: { externalDeleted: true, externallyModified: true },
            });
            dispatch({
              type: "ADD_LOG",
              level: "warn",
              source: "fs",
              message: `External change detected: ${p} was removed on disk.`,
            });
          } else if (
            st.exists &&
            st.mtime_ns !== undefined &&
            local.mtimeNs !== null &&
            local.mtimeNs !== undefined &&
            st.mtime_ns !== local.mtimeNs &&
            !local.externallyModified
          ) {
            dispatch({
              type: "SET_DISK_FILE_STATE",
              path: p,
              patch: { externallyModified: true },
            });
            dispatch({
              type: "ADD_LOG",
              level: "warn",
              source: "fs",
              message: `External change detected: ${p} was modified outside the editor.`,
            });
          }
        }
      } catch {
        // Ignore transient poll errors while backend is restarting.
      }
    };

    const intervalId = window.setInterval(() => {
      void checkStats();
    }, 4000);
    const onFocus = () => void checkStats();
    window.addEventListener("focus", onFocus);

    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener("focus", onFocus);
    };
  }, [activeProject.source, activeProject.files, state.groups.primary.tabs, state.groups.secondary.tabs]);

  const saveActiveFile = useCallback(
    async (group?: EditorGroupId, force = false) => {
      const targetGroup = group ?? state.activeGroup;
      const path = state.groups[targetGroup].activeTab;
      if (!path) return;
      const file = activeProject.files[path];
      if (!file) return;

      if (activeProject.source === "backend-disk") {
        try {
          const res = await writeWorkspaceFile({
            path,
            content: file.content,
            encoding: file.encoding ?? "utf-8",
            expected_mtime_ns: force ? null : file.mtimeNs,
            force,
          });
          dispatch({
            type: "SET_DISK_FILE_STATE",
            path,
            patch: {
              savedContent: file.content,
              baselineContent: file.content,
              encoding: res.encoding,
              mtimeNs: res.mtime_ns,
              sha256: res.sha256,
              externallyModified: false,
              externalDeleted: false,
            },
          });
          dispatch({ type: "ADD_LOG", level: "info", source: "fs", message: `Saved ${path} to disk (${res.encoding}).` });
          dispatch({ type: "ADD_ACTIVITY", item: { title: "Saved to disk", detail: path, status: "completed" } });
          dispatch({ type: "ADD_TOOL_RUN", entry: { tool: "fs.write", target: path, status: "ok", durationMs: 2 } });
          return;
        } catch (err) {
          if (err instanceof FsConflictError) {
            dispatch({
              type: "SET_DISK_FILE_STATE",
              path,
              patch: { externallyModified: true },
            });
            dispatch({
              type: "ADD_LOG",
              level: "warn",
              source: "fs",
              message: `Save conflict on ${path}: modified externally on disk.`,
            });
            return;
          }
          const msg = err instanceof Error ? err.message : String(err);
          dispatch({ type: "ADD_LOG", level: "error", source: "fs", message: `Failed saving ${path}: ${msg}` });
          dispatch({ type: "ADD_TOOL_RUN", entry: { tool: "fs.write", target: path, status: "error", durationMs: 0 } });
          return;
        }
      }

      if (file.fromDisk) {
        try {
          const wrote = await writeFileToDisk(activeProject.id, path, file.content);
          if (wrote) {
            dispatch({ type: "MARK_FILE_SAVED", path, content: file.content });
            return;
          }
        } catch (err) {
          dispatch({
            type: "ADD_LOG",
            level: "error",
            source: "fs",
            message: `Failed writing ${path} to disk: ${err instanceof Error ? err.message : String(err)}`,
          });
          return;
        }
      }
      dispatch({ type: "MARK_FILE_SAVED", path, content: file.content });
    },
    [state.activeGroup, state.groups, activeProject],
  );

  const createEntry = useCallback(
    async (kind: "file" | "folder", relPath: string) => {
      const clean = normalizePath(relPath);
      if (!clean) return;
      if (activeProject.source !== "backend-disk") {
        dispatch({ type: kind === "file" ? "CREATE_FILE" : "CREATE_FOLDER", path: clean });
        return;
      }
      try {
        if (kind === "file") {
          await createWorkspaceFile(clean, "");
          await refreshDiskTree();
          dispatch({ type: "OPEN_FILE", path: clean });
          dispatch({ type: "ADD_LOG", level: "info", source: "fs", message: `Created file ${clean} on disk.` });
          dispatch({ type: "ADD_TOOL_RUN", entry: { tool: "fs.createFile", target: clean, status: "ok", durationMs: 2 } });
        } else {
          await createWorkspaceFolder(clean);
          await refreshDiskTree();
          dispatch({ type: "ADD_LOG", level: "info", source: "fs", message: `Created folder ${clean}/ on disk.` });
          dispatch({ type: "ADD_TOOL_RUN", entry: { tool: "fs.createFolder", target: clean, status: "ok", durationMs: 2 } });
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to create entry.";
        dispatch({ type: "ADD_LOG", level: "error", source: "fs", message: msg });
        dispatch({ type: "SET_BOTTOM_TAB", tab: "logs" });
      }
    },
    [activeProject.source, refreshDiskTree],
  );

  const renameEntry = useCallback(
    async (oldPath: string, newPath: string, isFolder: boolean) => {
      const cleanOld = normalizePath(oldPath);
      const cleanNew = normalizePath(newPath);
      if (!cleanOld || !cleanNew || cleanOld === cleanNew) return;
      if (activeProject.source !== "backend-disk") {
        dispatch({ type: "RENAME_PATH", oldPath: cleanOld, newPath: cleanNew, isFolder });
        return;
      }
      try {
        await renameWorkspaceEntry(cleanOld, cleanNew);
        dispatch({ type: "RENAME_PATH", oldPath: cleanOld, newPath: cleanNew, isFolder });
        await refreshDiskTree();
        dispatch({ type: "ADD_LOG", level: "info", source: "fs", message: `Renamed ${cleanOld} -> ${cleanNew} on disk.` });
        dispatch({ type: "ADD_TOOL_RUN", entry: { tool: "fs.rename", target: `${cleanOld} -> ${cleanNew}`, status: "ok", durationMs: 2 } });
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to rename entry.";
        dispatch({ type: "ADD_LOG", level: "error", source: "fs", message: msg });
        dispatch({ type: "SET_BOTTOM_TAB", tab: "logs" });
      }
    },
    [activeProject.source, refreshDiskTree],
  );

  const deleteEntry = useCallback(
    async (relPath: string, isFolder: boolean) => {
      const clean = normalizePath(relPath);
      if (!clean) return;
      if (activeProject.source !== "backend-disk") {
        dispatch({ type: "DELETE_PATH", path: clean, isFolder });
        return;
      }
      try {
        await deleteWorkspaceEntry(clean, true);
        dispatch({ type: "DELETE_PATH", path: clean, isFolder });
        await refreshDiskTree();
        dispatch({ type: "ADD_LOG", level: "warn", source: "fs", message: `Deleted ${clean} from disk.` });
        dispatch({ type: "ADD_TOOL_RUN", entry: { tool: "fs.delete", target: clean, status: "ok", durationMs: 2 } });
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Failed to delete entry.";
        dispatch({ type: "ADD_LOG", level: "error", source: "fs", message: msg });
        dispatch({ type: "SET_BOTTOM_TAB", tab: "logs" });
      }
    },
    [activeProject.source, refreshDiskTree],
  );

  const openDiskFolder = useCallback(async () => {
    // Prefer the backend directory browser modal so any local folder works across all browsers/Tauri.
    dispatch({ type: "SET_OPEN_FOLDER_MODAL", open: true });
  }, []);

  const createBlankProject = useCallback((name: string) => {
    const clean = name.trim();
    if (!clean) return;
    const id = `proj-${clean.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${Date.now().toString(36)}`;
    const readme = `# ${clean}\n\nLocal offline workspace created inside Offline AI IDE.\n`;
    const project: Project = {
      id,
      name: clean,
      rootPath: `workspace://${clean}`,
      branch: "main",
      source: "local-workspace",
      folders: [],
      commits: [],
      files: {
        "README.md": {
          path: "README.md",
          content: readme,
          savedContent: readme,
          baselineContent: readme,
          language: "markdown",
          fromDisk: false,
        },
      },
    };
    dispatch({ type: "ADD_PROJECT", project, activate: true });
    dispatch({ type: "SET_NEW_PROJECT_OPEN", open: false });
  }, []);

  const value = useMemo<IDEContextValue>(
    () => ({
      state,
      activeProject,
      gitChanges,
      activeConversation,
      dispatch,
      saveActiveFile,
      openDiskFolder,
      openBackendDirectory,
      refreshDiskTree,
      loadDiskFile,
      createEntry,
      renameEntry,
      deleteEntry,
      createBlankProject,
    }),
    [
      state,
      activeProject,
      gitChanges,
      activeConversation,
      saveActiveFile,
      openDiskFolder,
      openBackendDirectory,
      refreshDiskTree,
      loadDiskFile,
      createEntry,
      renameEntry,
      deleteEntry,
      createBlankProject,
    ],
  );

  return <IDEContext.Provider value={value}>{children}</IDEContext.Provider>;
}

export function useIDE(): IDEContextValue {
  const ctx = useContext(IDEContext);
  if (!ctx) {
    throw new Error("useIDE must be used within an IDEProvider.");
  }
  return ctx;
}
