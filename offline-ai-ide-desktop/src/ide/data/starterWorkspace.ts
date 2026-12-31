import type { Project, ProjectFile } from "../types/ide";
import { inferLanguageFromPath } from "../services/monaco";

function makeFile(path: string, content: string, baseline?: string | null): ProjectFile {
  return {
    path,
    content,
    savedContent: content,
    baselineContent: baseline === undefined ? content : baseline,
    language: inferLanguageFromPath(path),
    fromDisk: false,
  };
}

export function createStarterProjects(): Project[] {
  const ideFiles: Record<string, ProjectFile> = {
    "README.md": makeFile(
      "README.md",
      `# Offline AI IDE

Local-first coding workspace built with React, TypeScript, Monaco Editor, FastAPI, and SQLite.

## Shortcuts
- \`Ctrl+K\` / \`Ctrl+Shift+P\`: Command Palette
- \`Ctrl+P\`: Quick Open File
- \`Ctrl+S\`: Save Active File
- \`Ctrl+\\\`: Toggle Split Editor
- \`Ctrl+B\`: Toggle Left Sidebar
- \`Ctrl+J\`: Toggle Bottom Panel
- \`Ctrl+L\`: Toggle AI Sidebar
- \`Ctrl+,\`: Open Settings
`,
    ),
    "config/default.json": makeFile(
      "config/default.json",
      `{
  "app": {
    "name": "Offline AI IDE",
    "version": "0.1.0",
    "offlineMode": true
  },
  "backend": {
    "host": "127.0.0.1",
    "port": 8000
  },
  "database": {
    "engine": "sqlite",
    "path": "data/offline_ai_ide.db"
  }
}
`,
    ),
    "backend/app/main.py": makeFile(
      "backend/app/main.py",
      `from fastapi import FastAPI
from app.api.router import api_router

app = FastAPI(title="Offline AI IDE Backend", version="0.1.0")
app.include_router(api_router)


@app.get("/")
def read_root() -> dict[str, str]:
    return {
        "service": "offline-ai-ide-backend",
        "health": "/api/health",
    }
`,
    ),
    "frontend/src/main.ts": makeFile(
      "frontend/src/main.ts",
      `export interface WorkspaceStatus {
  name: string;
  offlineMode: boolean;
  ready: boolean;
}

export function getWorkspaceStatus(name: string): WorkspaceStatus {
  return {
    name,
    offlineMode: true,
    ready: true,
  };
}
`,
    ),
    "frontend/src/styles.css": makeFile(
      "frontend/src/styles.css",
      `:root {
  color-scheme: dark;
  --surface: #11141c;
  --accent: #5b8cff;
}

body {
  margin: 0;
  background: #0b0d12;
  color: #e4e8f0;
}
`,
    ),
  };

  return [
    {
      id: "offline-ai-ide",
      name: "offline-ai-ide",
      rootPath: "workspace://offline-ai-ide",
      branch: "main",
      source: "local-workspace",
      files: ideFiles,
      folders: ["backend", "backend/app", "config", "frontend", "frontend/src"],
      commits: [],
    },
  ];
}
