export type LeftSidebarTab = "explorer" | "search" | "git" | "history";
export type RightSidebarTab = "chat" | "agent" | "history" | "activity";
export type BottomPanelTab = "terminal" | "logs" | "problems" | "tests";
export type SettingsTab = "models" | "memory" | "security" | "editor" | "shortcuts" | "backend";
export type AgentMode = "ask" | "edit" | "plan" | "agent";
export type EditorGroupId = "primary" | "secondary";
export type GitChangeKind = "modified" | "added" | "deleted";
export type LogLevel = "info" | "warn" | "error";

export interface ProjectFile {
  path: string;
  content: string;
  savedContent: string;
  baselineContent: string | null;
  language: string;
  deleted?: boolean;
  staged?: boolean;
  fromDisk?: boolean;
  loaded?: boolean;
  loading?: boolean;
  loadError?: string | null;
  encoding?: string;
  mtimeNs?: number | null;
  sha256?: string | null;
  readonly?: boolean;
  externallyModified?: boolean;
  externalDeleted?: boolean;
}

export interface ProjectCommit {
  id: string;
  message: string;
  timestamp: string;
  filesChanged: number;
}

export interface Project {
  id: string;
  name: string;
  rootPath: string;
  branch: string;
  source: "local-workspace" | "disk-handle" | "backend-disk";
  files: Record<string, ProjectFile>;
  folders: string[];
  commits: ProjectCommit[];
}

export interface EditorGroupState {
  tabs: string[];
  activeTab: string | null;
  diffMode: boolean;
  pendingReveal?: {
    path: string;
    line: number;
    column: number;
    nonce: number;
  } | null;
}

export interface CursorPosition {
  lineNumber: number;
  column: number;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  timestamp: string;
  mode?: AgentMode;
  model?: string;
  attachedFile?: string | null;
  attachedFiles?: string[];
  contextSources?: Array<{
    kind: string;
    label: string;
    path: string | null;
    chars: number;
    truncated: boolean;
  }>;
  contextChars?: number;
  status?: "loading" | "streaming" | "done" | "error";
  tokensPerSec?: number;
  durationMs?: number;
  error?: string;
}

export interface Conversation {
  id: string;
  title: string;
  projectId: string;
  createdAt: string;
  updatedAt: string;
  messages: ChatMessage[];
}

export interface LogEntry {
  id: string;
  timestamp: string;
  level: LogLevel;
  source: string;
  message: string;
}

export interface ProblemMarker {
  id: string;
  path: string;
  severity: "error" | "warning" | "info";
  message: string;
  line: number;
  column: number;
  source?: string;
}

export interface TaskActivityItem {
  id: string;
  title: string;
  detail: string;
  status: "completed" | "waiting" | "info";
  timestamp: string;
}

export interface ToolExecutionEntry {
  id: string;
  tool: string;
  target: string;
  status: "ok" | "pending" | "error" | "unavailable";
  durationMs: number;
  timestamp: string;
}

export interface EditorPreferences {
  fontSize: number;
  tabSize: number;
  wordWrap: "off" | "on";
  minimap: boolean;
  lineNumbers: "on" | "off";
}

export interface PanelLayout {
  leftOpen: boolean;
  rightOpen: boolean;
  bottomOpen: boolean;
  splitOpen: boolean;
  leftWidth: number;
  rightWidth: number;
  bottomHeight: number;
  splitRatio: number;
}

export const AGENT_MODES: Array<{
  id: AgentMode;
  label: string;
  description: string;
}> = [
  { id: "ask", label: "Ask", description: "Questions & explanations (read-only)" },
  { id: "edit", label: "Edit", description: "Targeted code edits across files" },
  { id: "plan", label: "Plan", description: "Design changes before applying" },
  { id: "agent", label: "Agent", description: "Autonomous multi-step coding loop" },
];
