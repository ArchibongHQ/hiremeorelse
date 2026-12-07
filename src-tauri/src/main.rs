// HireMeOrElse — Tauri v2 shell entry point (PRD §14 R1/R2).
// The Python sidecar (FastAPI + WebSockets, localhost only) does the heavy
// work: discovery, tailoring, submission, MCP. Rust owns the window, the
// OS keychain, and sidecar lifecycle — nothing else.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod commands;
mod keychain;
mod sidecar;

use std::sync::Arc;
use tauri::Manager;
use tokio::sync::Mutex;

pub struct AppState {
    /// Handle to the running Python sidecar process, if started.
    pub sidecar: Arc<Mutex<Option<sidecar::SidecarHandle>>>,
}

fn main() {
    env_logger::init();

    let state = AppState {
        sidecar: Arc::new(Mutex::new(None)),
    };

    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .plugin(tauri_plugin_notification::init())
        .manage(state)
        // On startup: launch the Python sidecar on 127.0.0.1:8765 and wait
        // for its /api/v1/health endpoint before the UI calls it.
        .setup(|app| {
            let handle = app.handle().clone();
            tauri::async_runtime::spawn(async move {
                if let Err(err) = sidecar::start_sidecar(&handle).await {
                    log::error!("sidecar failed to start: {err}");
                }
            });
            Ok(())
        })
        // On exit: stop the sidecar so no Python process outlives the app.
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                let handle = window.app_handle().clone();
                tauri::async_runtime::spawn(async move {
                    sidecar::stop_sidecar(&handle).await;
                });
            }
        })
        .invoke_handler(tauri::generate_handler![
            commands::sidecar_health,
            commands::open_apply_url,
            commands::telegram_handshake,
            keychain::keychain_set,
            keychain::keychain_get_present,
            keychain::keychain_delete,
        ])
        .run(tauri::generate_context!())
        .expect("error while running HireMeOrElse");
}
