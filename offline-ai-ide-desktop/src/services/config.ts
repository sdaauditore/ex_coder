import { invoke } from "@tauri-apps/api/core";
import type { AppConfig, AppInfo, ScreenId } from "../types/app";

const FALLBACK_KEY = "offline_ai_ide_desktop_config_v1";

export function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

const VALID_SCREENS = new Set<ScreenId>(["welcome", "hardware", "models", "ide", "settings"]);

function normalizeScreen(raw: string | undefined, fallback: ScreenId): ScreenId {
  if (raw && VALID_SCREENS.has(raw as ScreenId)) {
    return raw as ScreenId;
  }
  return fallback;
}

function readFallback(): AppConfig {
  try {
    const raw = window.localStorage.getItem(FALLBACK_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<AppConfig>;
      return {
        firstLaunchCompleted: Boolean(parsed.firstLaunchCompleted),
        launchCount: Number(parsed.launchCount ?? 0) + 1,
        lastScreen: normalizeScreen(parsed.lastScreen, "welcome"),
        theme: parsed.theme ?? "dark",
        sidebarCollapsed: Boolean(parsed.sidebarCollapsed),
        windowWidth: Number(parsed.windowWidth ?? 1440),
        windowHeight: Number(parsed.windowHeight ?? 900),
        dbPath: "browser localStorage (preview outside Tauri)",
      };
    }
  } catch {
    // ignore storage errors
  }
  return {
    firstLaunchCompleted: false,
    launchCount: 1,
    lastScreen: "welcome",
    theme: "dark",
    sidebarCollapsed: false,
    windowWidth: 1440,
    windowHeight: 900,
    dbPath: "browser localStorage (preview outside Tauri)",
  };
}

function writeFallback(cfg: AppConfig): AppConfig {
  try {
    window.localStorage.setItem(FALLBACK_KEY, JSON.stringify(cfg));
  } catch {
    // ignore
  }
  return cfg;
}

export async function loadAppConfig(): Promise<AppConfig> {
  if (isTauriRuntime()) {
    const cfg = await invoke<AppConfig>("get_config");
    return {
      ...cfg,
      lastScreen: normalizeScreen(cfg.lastScreen, "welcome"),
    };
  }
  return writeFallback(readFallback());
}

export async function loadAppInfo(): Promise<AppInfo> {
  if (isTauriRuntime()) {
    return invoke<AppInfo>("get_app_info");
  }
  return {
    name: "Offline AI IDE",
    version: "0.1.0",
    dbPath: "browser localStorage (preview outside Tauri)",
    storageEngine: "Browser localStorage fallback (run Tauri desktop app for SQLite)",
  };
}

export async function saveConfigValue(
  key: "first_launch_completed" | "last_screen" | "theme" | "sidebar_collapsed",
  value: string,
): Promise<AppConfig> {
  if (isTauriRuntime()) {
    const cfg = await invoke<AppConfig>("set_config", { key, value });
    return { ...cfg, lastScreen: normalizeScreen(cfg.lastScreen, "welcome") };
  }
  const current = readFallback();
  const next: AppConfig = {
    ...current,
    launchCount: current.launchCount - 1,
    ...(key === "first_launch_completed" ? { firstLaunchCompleted: value === "true" } : {}),
    ...(key === "last_screen" ? { lastScreen: normalizeScreen(value, "welcome") } : {}),
    ...(key === "theme" ? { theme: value } : {}),
    ...(key === "sidebar_collapsed" ? { sidebarCollapsed: value === "true" } : {}),
  };
  return writeFallback(next);
}

export async function completeFirstLaunchSetup(): Promise<AppConfig> {
  if (isTauriRuntime()) {
    const cfg = await invoke<AppConfig>("complete_setup");
    return { ...cfg, lastScreen: normalizeScreen(cfg.lastScreen, "ide") };
  }
  const current = readFallback();
  return writeFallback({
    ...current,
    launchCount: Math.max(1, current.launchCount - 1),
    firstLaunchCompleted: true,
    lastScreen: "ide",
  });
}

export async function resetFirstLaunchSetup(): Promise<AppConfig> {
  if (isTauriRuntime()) {
    const cfg = await invoke<AppConfig>("reset_setup");
    return { ...cfg, lastScreen: normalizeScreen(cfg.lastScreen, "welcome") };
  }
  const current = readFallback();
  return writeFallback({
    ...current,
    launchCount: Math.max(1, current.launchCount - 1),
    firstLaunchCompleted: false,
    lastScreen: "welcome",
  });
}
