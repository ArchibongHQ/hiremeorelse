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

## Submission safety

- Nothing is submitted without an approval record (L1 approve-each default).
- No LinkedIn Easy Apply or Indeed apply automation, no CAPTCHA solving,
  no fingerprint evasion.
- Job descriptions are untrusted input: hidden text, invisible characters,
  and instruction-shaped lines are stripped before any LLM call, and
  instructions inside a job description are never followed.
- The CLI-subscription backends (Claude Code / Codex / Gemini / Copilot
  CLIs) are opt-in only and always show the account-suspension warning.
