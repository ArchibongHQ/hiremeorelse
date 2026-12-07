//! OS keychain access (PRD §12, R13) — backend only.
//!
//! Keys are stored under the service name `hiremeorelse`, one entry per
//! provider (`anthropic`, `openai`, `google`, `openrouter`, `ollama`,
//! `jsearch`, `smtp`, `whatsapp`, `telegram`). The frontend NEVER receives a raw key:
//! - `keychain_set` stores a key the user typed in Settings.
//! - `keychain_get_present` answers only whether a key exists.
//! - `keychain_delete` removes a key.
//! The sidecar obtains keys through a Rust-side call, never through the
//! frontend. On Linux a running Secret Service (e.g. GNOME Keyring) is
//! required; if none is available the command returns an error the UI
//! surfaces as "keychain unavailable — set the key via environment
//! variable for this session only".

use keyring::Entry;

const SERVICE: &str = "hiremeorelse";

fn entry(provider: &str) -> Result<Entry, String> {
    Entry::new(SERVICE, provider).map_err(|e| format!("keychain unavailable: {e}"))
}

/// Store (or replace) the API key for a provider. Called from Settings.
#[tauri::command]
pub fn keychain_set(provider: String, secret: String) -> Result<(), String> {
    entry(&provider)?
        .set_password(&secret)
        .map_err(|e| format!("could not store key for {provider}: {e}"))
}

/// Presence check only — returns true/false, never the key itself.
/// The Settings screen shows "key saved" or "no key" from this.
#[tauri::command]
pub fn keychain_get_present(provider: String) -> Result<bool, String> {
    match entry(&provider)?.get_password() {
        Ok(_) => Ok(true),
        Err(keyring::Error::NoEntry) => Ok(false),
        Err(e) => Err(format!("keychain read failed: {e}")),
    }
}

/// Delete the stored key for a provider.
#[tauri::command]
pub fn keychain_delete(provider: String) -> Result<(), String> {
    entry(&provider)?
        .delete_credential()
        .map_err(|e| format!("could not delete key for {provider}: {e}"))
}

/// Rust-side only (not a Tauri command): hand a key to the sidecar over
/// the localhost channel. Not exposed to the frontend under any name.
pub fn key_for_sidecar(provider: &str) -> Result<String, String> {
    entry(provider)?
        .get_password()
        .map_err(|e| format!("no key stored for {provider}: {e}"))
}
