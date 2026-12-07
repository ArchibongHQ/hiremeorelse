# Security Policy

## Supported versions

Phase 0 (0.1.x) is the current development line. Security fixes land on
`main` via pull request.

## Reporting a vulnerability

Do **not** open a public issue for a security vulnerability. Email the
maintainer (Peter Archibong (ArchibongHQ)) privately with:

- what the issue is and where it lives (file + line if you can),
- steps to reproduce,
- what an attacker could do with it.

You will get a reply confirming receipt, and a fix (or a workaround) before
any public disclosure.

## Secrets handling

- API keys live in the OS keychain at runtime (backend only; the frontend
  never sees raw keys). In development, use environment variables.
- Never commit a key, token, password, `.env` file, master resume, or
  tracker database. They are gitignored from day one; if one ever lands in
  a commit, treat it as compromised: revoke it, purge the history, and say
  so in the pull request.
- Tests use fake keys only (for example the literal string
  `"fake-key-for-test-only"`).

## Localhost transports (opt-in token)

The Python sidecar (FastAPI, `127.0.0.1:8765`) and the MCP
Streamable HTTP transport (also loopback by default) accept any local
caller unless a token is configured — the desktop app is the only
intended client, and the OS user is the trust boundary. Any other
process running as the user can reach them too, so both support an
opt-in Bearer token for users who want the hole closed:

- `HIREMEORELSE_LOCAL_TOKEN` — one token for both transports.
- `HIREMEORELSE_SIDECAR_TOKEN` — sidecar-only; wins over the shared
  one for the sidecar (or pass `--token` to the sidecar).
- `HIREMEORELSE_MCP_TOKEN` — MCP-only; wins over the shared one for
  the MCP transport (or pass `--token` to the MCP server).

When a token is set, every request must carry
`Authorization: Bearer <token>` — including the sidecar's
`/api/v1/health`, which the Tauri shell polls (it sends the token when
it is set in the environment). The sidecar's WebSocket accepts the
same header, or `?token=<token>`. Anything else is refused (HTTP 401,
WebSocket close 4401) before any handler runs. When no token is set,
both transports stay open, exactly as before.

The token lives in the environment only: never hardcoded, never in a
committed file, never on a command line where it would show in `ps`,
never logged. An empty value counts as unset. Comparison is
constant-time. A remote MCP bind still refuses to start without a
token at all.

Known gap: with a token set, the React frontend's direct `fetch`
calls to the sidecar (`app/src/lib/api.ts`) get 401 until the
frontend is handed the token — there is no Tauri command for that
yet. The token is off by default, so this bites only users who opt
in; wiring the frontend through is open work, not part of this change.

## Submission safety

- Nothing is submitted without an approval record (L1 approve-each default).
- No LinkedIn Easy Apply or Indeed apply automation, no CAPTCHA solving,
  no fingerprint evasion.
- Job descriptions are untrusted input: hidden text, invisible characters,
  and instruction-shaped lines are stripped before any LLM call, and
  instructions inside a job description are never followed.
- The CLI-subscription backends (Claude Code / Codex / Gemini / Copilot
  CLIs) are opt-in only and always show the account-suspension warning.
