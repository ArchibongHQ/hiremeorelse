# Contributing to HireMeOrElse

## Ground rules

- **Clean-room only.** Re-implement behaviour from specs and tests. Do not
  copy code from any competitor repository.
- **No personal data in the repo, ever.** No master resumes, API keys,
  tracker databases, or `.env` files — in code, fixtures, or pull requests.
  Test fixtures use fake names, fake keys, and fake URLs. See `.gitignore`
  and `SECURITY.md`.
- **Branch + pull request + atomic commits.** Never commit directly to
  `main`. Small commits, one logical unit each, in Conventional Commits
  form (`feat: …`, `fix: …`, `test: …`). Signed commits.
- **No agent/assistant name in public repos.** The owner is named only as
  Peter Archibong (ArchibongHQ) in owner spots (README maintainer line,
  LICENSE, authors).
- **Tests with every change.** Python 3.12, stdlib + `unittest` only in
  Phase 0 — no new dependencies without a recorded decision. Run the suite:

```bash
python3 -m unittest discover -s tests -v
```

## What a good change looks like

1. One source adapter = one folder, one documented contract.
2. The quality gate runs before any LLM call, and every rejection logs a reason.
3. No claim appears in a tailored document unless it is traceable to the
   master resume.
4. No model IDs hardcoded; no secrets in code, logs, or tests.
5. Nothing is submitted without an approval record (L1 default).

## Reporting bugs

Open an issue with the steps to reproduce, the expected behaviour, and what
actually happened. Do not paste personal data, keys, or real CV content.
