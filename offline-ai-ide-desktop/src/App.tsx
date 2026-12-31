import { useEffect, useState } from "react";
import { SidebarNav } from "./components/SidebarNav";
import { HardwareSetupScreen } from "./screens/HardwareSetupScreen";
import { MainIDEScreen } from "./screens/MainIDEScreen";
import { ModelConfigScreen } from "./screens/ModelConfigScreen";
import { SettingsScreen } from "./screens/SettingsScreen";
import { WelcomeScreen } from "./screens/WelcomeScreen";
import {
  completeFirstLaunchSetup,
  loadAppConfig,
  loadAppInfo,
  resetFirstLaunchSetup,
  saveConfigValue,
} from "./services/config";
import type { AppConfig, AppInfo, ScreenId } from "./types/app";

export function App() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [appInfo, setAppInfo] = useState<AppInfo | null>(null);
  const [activeScreen, setActiveScreen] = useState<ScreenId>("welcome");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    Promise.all([loadAppConfig(), loadAppInfo()])
      .then(([cfg, info]) => {
        if (!mounted) return;
        setConfig(cfg);
        setAppInfo(info);
        // First launch shows Welcome; subsequent launches open Main IDE once setup is complete.
        setActiveScreen(cfg.firstLaunchCompleted ? "ide" : "welcome");
      })
      .catch((err) => {
        if (!mounted) return;
        setError(err instanceof Error ? err.message : "Failed to initialize application configuration.");
      });
    return () => {
      mounted = false;
    };
  }, []);

  const handleNavigate = (screen: ScreenId) => {
    setActiveScreen(screen);
    void saveConfigValue("last_screen", screen).then(setConfig).catch(() => {});
  };

  const handleToggleCollapse = () => {
    if (!config) return;
    const next = !config.sidebarCollapsed;
    setConfig({ ...config, sidebarCollapsed: next });
    void saveConfigValue("sidebar_collapsed", String(next)).then(setConfig).catch(() => {});
  };

  const handleCompleteSetup = () => {
    void completeFirstLaunchSetup()
      .then((updated) => {
        setConfig(updated);
        setActiveScreen("ide");
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to save setup state."));
  };

  const handleResetSetup = () => {
    void resetFirstLaunchSetup()
      .then((updated) => {
        setConfig(updated);
        setActiveScreen("welcome");
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to reset setup state."));
  };

  if (error) {
    return (
      <div className="flex h-full items-center justify-center bg-canvas p-8 text-center">
        <div className="max-w-md rounded-lg border border-warn/40 bg-surface p-6 text-xs text-ink-secondary">
          <div className="mb-2 text-sm font-semibold text-ink">Initialization Error</div>
          <p className="font-mono">{error}</p>
        </div>
      </div>
    );
  }

  if (!config) {
    return (
      <div className="flex h-full items-center justify-center bg-canvas text-xs text-ink-muted">
        Loading Offline AI IDE…
      </div>
    );
  }

  return (
    <div className="flex h-full w-full overflow-hidden bg-canvas text-ink">
      <SidebarNav
        activeScreen={activeScreen}
        collapsed={config.sidebarCollapsed}
        setupCompleted={config.firstLaunchCompleted}
        onSelect={handleNavigate}
        onToggleCollapse={handleToggleCollapse}
      />
      <main className="min-w-0 flex-1 overflow-hidden">
        {activeScreen === "welcome" && (
          <WelcomeScreen
            setupCompleted={config.firstLaunchCompleted}
            launchCount={config.launchCount}
            onNavigate={handleNavigate}
            onCompleteSetup={handleCompleteSetup}
          />
        )}
        {activeScreen === "hardware" && <HardwareSetupScreen onNavigate={handleNavigate} />}
        {activeScreen === "models" && (
          <ModelConfigScreen
            onNavigate={handleNavigate}
            onCompleteSetup={handleCompleteSetup}
          />
        )}
        {activeScreen === "ide" && <MainIDEScreen onNavigate={handleNavigate} />}
        {activeScreen === "settings" && (
          <SettingsScreen
            config={config}
            appInfo={appInfo}
            onCompleteSetup={handleCompleteSetup}
            onResetSetup={handleResetSetup}
          />
        )}
      </main>
    </div>
  );
}
