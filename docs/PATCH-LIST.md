# Repo-root verification — Phase 5 patch list
<!-- Checked 7 Dec 2026 against ~/workspace/hiremeorelse/ (the repo branch -->
<!-- checkout) and P0 staging. This file RECORDS fixes; nothing in the repo -->
<!-- branch was edited by Phase 5. Apply as a branch + PR with atomic -->
<!-- signed commits, per the standing GitHub workflow. -->

## What was checked

- `README.md`, `CONTRIBUTING.md`, `SECURITY.md`, `SKILL.md`, `LICENSE`,
  `pyproject.toml` at the repo root, diffed against P0 staging
  (`~/workspace/scratch/hiremeorelse-build/p0-foundation/`).
- Grep: the forbidden assistant-name term (case-insensitive), "MIT" as a licence claim, secrets
  (api_key / sk- / token values), invented claims.

## Result: no fixes needed

- Repo root is byte-identical to P0 staging for README.md, SKILL.md,
  and LICENSE (diff produced no output). CONTRIBUTING.md and SECURITY.md
  match the P0 versions in content (same rules, same wording).
- Licence: AGPL-3.0 everywhere. LICENSE file is the AGPL-3.0 text with
  "Copyright (c) 2026 Peter Archibong (ArchibongHQ)".
- No forbidden assistant-name term anywhere in the repo root files.
- No MIT badge and no MIT licence claim: the only "MIT" mentions are
  (a) the feature-comparison table cell for ai-job-search (MIT — correct,
  that project is MIT-licensed), and (b) the Jake's Resume template note
  (the template itself is MIT-licensed — correct, and it is a template
  licence, not the project licence). Neither contradicts AGPL-3.0.
- No secrets in any repo-root file. The README's LLM example uses the
  placeholder `your-model-id-here` and an env-var reference, not a key.
- Feature comparison: verified against Plan §11 / PRD §16 — the table's
  claims (JustHireMe AGPL-3.0 local-first, AutoApplyr proprietary SaaS
  with L1/L2/L3, ai-job-search MIT one-job-at-a-time) match the plan's
  research. The "inspired by" note names all three sources and states
  clean-room re-implementation.
- Owner naming: "Peter Archibong (ArchibongHQ)" appears only in owner
  spots (LICENSE copyright, README maintainer line). No other personal
  or company names in the repo root files.

## Fixes to apply when the Phase 5 files land (not defects — additions)

1. README: add the desktop install section (download per OS from the
   GitHub Release), the landing-page link, and the Space demo link once
   the demo is deployed. Add the Phase 5 layout (src-tauri/, app/,
   landing/, demo/, docs/, config/, skills/).
2. README: add the "What ships in 0.1.0" summary from docs/RELEASE.md
   and the open-items list (native build, sidecar server, MCP transport).
3. CONTRIBUTING: add the frontend workflow (`cd app && npm ci &&
   npm run build`, `npm run typecheck`) and the Tauri workflow
   (`cargo tauri dev` / `cargo tauri build`) alongside the Python one.
4. SECURITY: add the keychain note (keys in the OS keychain via the Rust
   `keyring` crate; the frontend never sees raw keys) and the demo note
   (the Space demo takes no keys and submits nothing).
5. `.gitignore`: the repo-root `.gitignore` EXISTS and is good (personal
   data, secrets, `*.db`, `*.pdf`/`*.docx` covered — verified 7 Dec 2026;
   the earlier "no .gitignore" note was wrong, caused by a non-hidden
   `ls`). One gap to patch at merge time: it has no entries for the new
   Phase 5 build outputs — add `app/node_modules/`, `app/dist/`,
   `src-tauri/target/`, and `src-tauri/resources/hiremeorelse-sidecar*`
   (the packaged sidecar binary). Small patch, not a blocker.
