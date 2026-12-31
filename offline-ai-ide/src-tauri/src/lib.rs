mod backend;
mod commands;

use backend::BackendManager;
use tauri::{Manager, RunEvent};

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let app_data_dir = app
                .path()
                .app_data_dir()
                .expect("failed to resolve OS app data directory");
            let manager = BackendManager::new(app_data_dir);
            let api_base = manager.api_base_url();

            // Start backend automatically so no separate terminal is required.
            let _ = manager.ensure_started();

            // Inject resolved backend URL into the webview window.
            if let Some(window) = app.get_webview_window("main") {
                let script = format!("window.__OFFLINE_IDE_API_BASE__ = {:?};", api_base);
                let _ = window.eval(&script);
            }

            app.manage(manager);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::get_desktop_status,
            commands::get_startup_config,
            commands::save_startup_config,
            commands::restart_backend,
            commands::check_ollama_connection,
        ])
        .build(tauri::generate_context!())
        .expect("error while building Offline AI IDE desktop shell");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            if let Some(manager) = app_handle.try_state::<BackendManager>() {
                manager.shutdown_gracefully();
            }
        }
    });
}
