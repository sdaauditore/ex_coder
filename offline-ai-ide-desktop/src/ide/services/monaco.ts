import * as monaco from "monaco-editor";
import editorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";
import jsonWorker from "monaco-editor/esm/vs/language/json/json.worker?worker";
import cssWorker from "monaco-editor/esm/vs/language/css/css.worker?worker";
import htmlWorker from "monaco-editor/esm/vs/language/html/html.worker?worker";
import tsWorker from "monaco-editor/esm/vs/language/typescript/ts.worker?worker";

let initialized = false;

export const OFFLINE_IDE_THEME = "offline-ide-dark";

export function ensureMonacoInitialized(): void {
  if (initialized) return;

  self.MonacoEnvironment = {
    getWorker(_moduleId: string, label: string): Worker {
      if (label === "json") return new jsonWorker();
      if (label === "css" || label === "scss" || label === "less") return new cssWorker();
      if (label === "html" || label === "handlebars" || label === "razor") return new htmlWorker();
      if (label === "typescript" || label === "javascript") return new tsWorker();
      return new editorWorker();
    },
  };

  monaco.editor.defineTheme(OFFLINE_IDE_THEME, {
    base: "vs-dark",
    inherit: true,
    rules: [
      { token: "comment", foreground: "6b7488", fontStyle: "italic" },
      { token: "keyword", foreground: "8ea8ff" },
      { token: "string", foreground: "8bd5a8" },
      { token: "number", foreground: "f0b97a" },
      { token: "type", foreground: "7fd4e6" },
    ],
    colors: {
      "editor.background": "#0b0d12",
      "editor.foreground": "#e4e8f0",
      "editor.lineHighlightBackground": "#141822",
      "editorLineNumber.foreground": "#4a5368",
      "editorLineNumber.activeForeground": "#a6b2cb",
      "editor.selectionBackground": "#273b6680",
      "editor.inactiveSelectionBackground": "#1f294066",
      "editorCursor.foreground": "#5b8cff",
      "editorGutter.background": "#0b0d12",
      "editorWidget.background": "#11141c",
      "editorWidget.border": "#222836",
      "editorSuggestWidget.background": "#11141c",
      "editorSuggestWidget.border": "#222836",
      "editorSuggestWidget.selectedBackground": "#1a2640",
      "editorIndentGuide.background1": "#1c2230",
      "editorIndentGuide.activeBackground1": "#2f3a52",
      "diffEditor.insertedTextBackground": "#34d39920",
      "diffEditor.removedTextBackground": "#f8717120",
      "scrollbarSlider.background": "#2b324380",
      "scrollbarSlider.hoverBackground": "#3d465db0",
    },
  });

  initialized = true;
}

const EXTENSION_LANGUAGE_MAP: Record<string, string> = {
  ts: "typescript",
  tsx: "typescript",
  mts: "typescript",
  cts: "typescript",
  js: "javascript",
  jsx: "javascript",
  mjs: "javascript",
  cjs: "javascript",
  py: "python",
  json: "json",
  jsonc: "json",
  html: "html",
  htm: "html",
  css: "css",
  scss: "scss",
  less: "less",
  md: "markdown",
  markdown: "markdown",
  yml: "yaml",
  yaml: "yaml",
  toml: "ini",
  ini: "ini",
  env: "ini",
  rs: "rust",
  go: "go",
  sql: "sql",
  sh: "shell",
  bash: "shell",
  ps1: "powershell",
  bat: "bat",
  cmd: "bat",
  xml: "xml",
  svg: "xml",
  txt: "plaintext",
};

export function inferLanguageFromPath(filePath: string): string {
  const fileName = filePath.split("/").pop() ?? filePath;
  const lower = fileName.toLowerCase();
  if (lower === "dockerfile") return "dockerfile";
  if (lower === ".gitignore" || lower.startsWith(".env")) return "ini";
  const lastDot = lower.lastIndexOf(".");
  if (lastDot === -1) return "plaintext";
  const ext = lower.slice(lastDot + 1);
  return EXTENSION_LANGUAGE_MAP[ext] ?? "plaintext";
}

export function getModelUriForFile(projectId: string, filePath: string): monaco.Uri {
  const encodedPath = filePath
    .split("/")
    .map((segment) => encodeURIComponent(segment))
    .join("/");
  return monaco.Uri.parse(`inmemory://offline-ide/${encodeURIComponent(projectId)}/${encodedPath}`);
}
