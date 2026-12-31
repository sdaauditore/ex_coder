mod backend;
mod db;

use backend::HardwareBackendManager;
use db::{AppConfig, AppInfo, ConfigDatabase};
use tauri::{LogicalSize, Manager, RunEvent, State, WindowEvent};

#[tauri::command]
fn get_config(state: State<'_, ConfigDatabase>) -> Result<AppConfig, String> {
    state.get_config()
}

#[tauri::command]
fn set_config(key: String, value: String, state: State<'_, ConfigDatabase>) -> Result<AppConfig, String> {
    state.set_value(&key, &value)
}

#[tauri::command]
fn complete_setup(state: State<'_, ConfigDatabase>) -> Result<AppConfig, String> {
    state.complete_setup()
}

#[tauri::command]
fn reset_setup(state: State<'_, ConfigDatabase>) -> Result<AppConfig, String> {
    state.reset_setup()
}

#[tauri::command]
fn get_backend_url(hw_backend: State<'_, HardwareBackendManager>) -> String {
    hw_backend.base_url()
}

#[tauri::command]
fn get_app_info(state: State<'_, ConfigDatabase>) -> AppInfo {
    AppInfo {
        name: "Offline AI IDE".to_string(),
        version: env!("CARGO_PKG_VERSION").to_string(),
        db_path: state.db_path_string(),
        storage_engine: "SQLite (bundled rusqlite, WAL mode)".to_string(),
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let app_data_dir = app
                .path()
                .app_data_dir()
                .expect("failed to resolve OS application data directory");

            let config_db = ConfigDatabase::open(app_data_dir.clone())
                .expect("failed to initialize SQLite configuration database");

            let hw_backend = HardwareBackendManager::new(app_data_dir);
            hw_backend.start();

            if let Ok(cfg) = config_db.get_config() {
                if let Some(win) = app.get_webview_window("main") {
                    let w = (cfg.window_width.clamp(1100, 3840)) as f64;
                    let h = (cfg.window_height.clamp(700, 2160)) as f64;
                    let _ = win.set_size(LogicalSize::new(w, h));
                    let _ = win.center();
                }
            }

            app.manage(config_db);
            app.manage(hw_backend);
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::Resized(size) = event {
                let scale = window.scale_factor().unwrap_or(1.0);
                let logical_w = (size.width as f64 / scale).round() as i64;
                let logical_h = (size.height as f64 / scale).round() as i64;
                if logical_w >= 1100 && logical_h >= 700 {
                    if let Some(db) = window.try_state::<ConfigDatabase>() {
                        let _ = db.set_value("window_width", &logical_w.to_string());
                        let _ = db.set_value("window_height", &logical_h.to_string());
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_config,
            set_config,
            complete_setup,
            reset_setup,
            get_backend_url,
            get_app_info,
        ])
        .build(tauri::generate_context!())
        .expect("error while building Offline AI IDE");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            if let Some(hw) = app_handle.try_state::<HardwareBackendManager>() {
                hw.shutdown();
            }
        }
    });
}
