// Copyright (c) 2026 Peter Archibong (ArchibongHQ)
// HireMeOrElse — Tauri v2 build script. AGPL-3.0.
//
// Required by Tauri v2: generates the runtime config and capability
// code from tauri.conf.json. Without this file `cargo tauri build`
// has no build step to run.
fn main() {
    tauri_build::build()
}
