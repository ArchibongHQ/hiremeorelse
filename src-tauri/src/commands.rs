//! Tauri commands the React frontend may call (PRD §13 app shell).
//!
//! Everything the frontend needs goes through the sidecar REST API
//! (docs/API-CONTRACT.md) over localhost. Only two things need native
//! commands: sidecar health (before the HTTP channel is up) and opening a
//! URL in the user's default browser (handoff for Tier C / manual
//! submission — the app never submits inside a hidden browser).

use crate::sidecar::SIDECAR_BASE_URL;

/// Is the Python sidecar up? The UI polls this while starting.
#[tauri::command]
pub async fn sidecar_health() -> Result<serde_json::Value, String> {
    let client = reqwest::Client::new();
    let mut req = client.get(format!("{SIDECAR_BASE_URL}/api/v1/health"));
    // With the opt-in localhost token set, the sidecar answers 401
    // without it — carry it, same as the startup poll in sidecar.rs.
    if let Some(token) = crate::sidecar::sidecar_token() {
        req = req.header("Authorization", format!("Bearer {token}"));
    }
    let resp = req
        .send()
        .await
        .map_err(|e| format!("sidecar unreachable: {e}"))?;
    resp.json::<serde_json::Value>()
        .await
        .map_err(|e| format!("bad health response: {e}"))
}

/// Open an apply URL in the user's default browser. Used for Tier C
/// (Workable) handoff and for any manual-submission-required application:
/// the tailored PDF is pre-downloaded first (P3 handoff), then this opens
/// the employer's page and the user submits. The URL must be http(s) and
/// must come from a lead the sidecar already validated (SSRF guard lives
/// in the P3 submission engine; this command re-checks the scheme).
#[tauri::command]
pub async fn open_apply_url(url: String) -> Result<(), String> {
    let parsed = url
        .parse::<url::Url>()
        .map_err(|_| "not a valid URL".to_string())?;
    if parsed.scheme() != "https" && parsed.scheme() != "http" {
        return Err("only http(s) URLs may be opened".to_string());
    }
    open::that(url).map_err(|e| format!("could not open browser: {e}"))?;
    Ok(())
}
