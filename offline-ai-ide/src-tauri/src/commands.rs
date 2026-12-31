use crate::backend::{BackendManager, DesktopStatus, StartupConfig};
use tauri::State;

#[tauri::command]
pub fn get_desktop_status(manager: State<'_, BackendManager>) -> DesktopStatus {
    manager.status()
}

#[tauri::command]
pub fn get_startup_config(manager: State<'_, BackendManager>) -> StartupConfig {
    manager.load_config()
}

#[tauri::command]
pub fn save_startup_config(
    config: StartupConfig,
    manager: State<'_, BackendManager>,
) -> Result<StartupConfig, String> {
    manager.save_config(&config)?;
    Ok(manager.load_config())
}

#[tauri::command]
pub fn restart_backend(manager: State<'_, BackendManager>) -> Result<DesktopStatus, String> {
    manager.restart()?;
    Ok(manager.status())
}

#[tauri::command]
pub fn check_ollama_connection(manager: State<'_, BackendManager>) -> bool {
    let cfg = manager.load_config();
    manager.check_ollama_running(&cfg)
}
