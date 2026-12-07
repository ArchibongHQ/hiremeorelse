//! Python sidecar lifecycle (PRD §14 R2/R12).
//!
//! The sidecar is a FastAPI + WebSockets server bound to 127.0.0.1 only
//! (never 0.0.0.0 — nothing on the network may reach it). The desktop app
//! spawns it as a child process and kills it on exit.
//!
//! Invocation order, in preference:
//! 1. A bundled `hiremeorelse-sidecar` executable next to the app binary
//!    (the packaged release; built from the `hiremeorelse` Python package
//!    plus a small FastAPI entrypoint — see docs/API-CONTRACT.md §1).
//! 2. `python3 -m hiremeorelse.sidecar` from a development checkout.
//!
//! The sidecar never receives API keys from the frontend. Keys live in the
//! OS keychain (see keychain.rs); the Rust backend hands them to the
//! sidecar over the localhost channel only, or the sidecar reads them from
//! the keychain itself through the same backend call. Either way the
//! frontend only ever sees `present: true/false`.

use std::path::PathBuf;
use std::process::Stdio;
use tauri::Manager;
use tokio::process::Command;

use crate::AppState;
use crate::keychain;

/// Hand a keychain secret to the sidecar child through its
/// environment (the child inherits it; it is never passed on the
/// command line, where it would show up in `ps`). Best-effort: if
/// no key is stored for the provider, the variable is simply absent
/// and the sidecar's own config refuses with a clear error.
fn inject_keychain_secret(cmd: &mut tokio::process::Command,
                          provider: &str, env_name: &str) {
    if let Ok(secret) = keychain::key_for_sidecar(provider) {
        cmd.env(env_name, secret);
    }
}

/// Loopback-only sidecar base URL. Keep in sync with docs/API-CONTRACT.md.
pub const SIDECAR_BASE_URL: &str = "http://127.0.0.1:8765";

/// Opt-in localhost token (see hiremeorelse/local_auth.py): when the
/// user sets HIREMEORELSE_SIDECAR_TOKEN (or the shared
/// HIREMEORELSE_LOCAL_TOKEN) before launching the app, the sidecar
/// requires `Authorization: Bearer <token>` on every call — including
/// the /api/v1/health poll below. Blank counts as unset. The child
/// process inherits the environment, so the token is never passed on
/// the command line (it would show up in `ps`).
pub(crate) fn sidecar_token() -> Option<String> {
    for name in ["HIREMEORELSE_SIDECAR_TOKEN", "HIREMEORELSE_LOCAL_TOKEN"] {
        if let Ok(value) = std::env::var(name) {
            if !value.trim().is_empty() {
                return Some(value.trim().to_string());
            }
        }
    }
    None
}

/// Telegram bot token, best-effort, from the OS keychain.
///
/// The Rust backend injects the token into the sidecar child process
/// environment at spawn, so the sidecar can send Telegram messages
/// without the token ever touching a file, SQLite, or the frontend.
/// The child inherits the environment (never the command line — a
/// token on the command line would show up in `ps`), the same
/// precedent as the localhost token above. Missing/unavailable means
/// "not linked": the sidecar simply has no token until the user links
/// a bot in Settings.
pub(crate) fn telegram_token_from_keychain() -> Option<String> {
    crate::keychain::key_for_sidecar("telegram").ok()
}

pub struct SidecarHandle {
    child: tokio::process::Child,
}

fn bundled_sidecar_path(app: &tauri::AppHandle) -> Option<PathBuf> {
    // Tauri v2 resource dir: <app>/resources/ on macOS, next to the exe
    // on Windows/Linux. The release workflow copies the sidecar binary
    // there (see .github/workflows/build.yml).
    let dir = app.path().resource_dir().ok()?;
    let candidate = dir.join("hiremeorelse-sidecar");
    if candidate.exists() {
        Some(candidate)
    } else {
        None
    }
}

pub async fn start_sidecar(app: &tauri::AppHandle) -> Result<(), String> {
    let state = app.state::<AppState>();
    let mut guard = state.sidecar.lock().await;
    if guard.is_some() {
        return Ok(()); // already running
    }

    let mut cmd = if let Some(bin) = bundled_sidecar_path(app) {
        let mut c = Command::new(bin);
        c.arg("--host").arg("127.0.0.1").arg("--port").arg("8765");
        c
    } else {
        // Development fallback: run the Python package from the checkout.
        let mut c = Command::new("python3");
        c.arg("-m")
            .arg("hiremeorelse.sidecar")
            .arg("--host")
            .arg("127.0.0.1")
            .arg("--port")
            .arg("8765");
        c
    };

    cmd.stdout(Stdio::null())
        .stderr(Stdio::piped())
        .kill_on_drop(true);

    // Channel secrets from the OS keychain (see keychain.rs): the
    // WhatsApp token the user typed in Settings is handed to the
    // sidecar through its environment. The Python side reads the
    // token from the env var only — never from a file.
    inject_keychain_secret(&mut cmd, "whatsapp", "HIREMEORELSE_WHATSAPP_TOKEN");
    // Telegram: hand the keychain-stored bot token to the sidecar
    // through the environment (inherited, never on the command line).
    // The sidecar keeps it in process memory only.
    if let Some(token) = telegram_token_from_keychain() {
        cmd.env("HIREMEORELSE_TELEGRAM_BOT_TOKEN", token);
    }

    let child = cmd
        .spawn()
        .map_err(|e| format!("failed to spawn sidecar: {e}"))?;
    *guard = Some(SidecarHandle { child });

    // Wait for readiness: poll /api/v1/health until it answers or we give
    // up after ~30 s. The UI shows "sidecar starting" until then.
    // With the opt-in token set, the poll carries it — without the
    // header the sidecar answers 401 and the app would wrongly report
    // that the sidecar never became healthy.
    let client = reqwest::Client::new();
    let token = sidecar_token();
    for _ in 0..60 {
        let mut req = client.get(format!("{SIDECAR_BASE_URL}/api/v1/health"));
        if let Some(token) = &token {
            req = req.header("Authorization", format!("Bearer {token}"));
        }
        if let Ok(resp) = req.send().await {
            if resp.status().is_success() {
                log::info!("sidecar healthy at {SIDECAR_BASE_URL}");
                return Ok(());
            }
        }
        tokio::time::sleep(std::time::Duration::from_millis(500)).await;
    }
    Err("sidecar did not become healthy within 30 s".to_string())
}

pub async fn stop_sidecar(app: &tauri::AppHandle) {
    let state = app.state::<AppState>();
    let mut guard = state.sidecar.lock().await;
    if let Some(mut handle) = guard.take() {
        let _ = handle.child.kill().await;
        let _ = handle.child.wait().await;
        log::info!("sidecar stopped");
    }
}
