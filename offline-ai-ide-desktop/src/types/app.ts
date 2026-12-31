export type ScreenId = "welcome" | "hardware" | "models" | "ide" | "settings";

export interface AppConfig {
  firstLaunchCompleted: boolean;
  launchCount: number;
  lastScreen: ScreenId;
  theme: string;
  sidebarCollapsed: boolean;
  windowWidth: number;
  windowHeight: number;
  dbPath: string;
}

export interface AppInfo {
  name: string;
  version: string;
  dbPath: string;
  storageEngine: string;
}
