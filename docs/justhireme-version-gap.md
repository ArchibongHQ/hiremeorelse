# JustHireMe version gap: v1.7.0 (site/releases) vs v1.4.0 (code on `main`)

<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## The gap

The JustHireMe project reports **v1.7.0** on its site and in release
write-ups, but the code on its `main` branch is **v1.4.0**. The two
numbers describe different things until proven otherwise, so do not
quote v1.7.0 as code-verified anywhere in this repo.

## Evidence (code side — verified 7 Dec 2026)

Read from a depth-1 clone of <https://github.com/vasu-devs/JustHireMe>,
HEAD `accdcdb` ("feat(website): Vercel analytics and a live waitlist
counter"):

| File | Version |
| --- | --- |
| `backend/core/version.py` | `APP_VERSION = "1.4.0"` |
| `package.json` | `"version": "1.4.0"` |
| `src-tauri/tauri.conf.json` | `"version": "1.4.0"` |
| `backend/pyproject.toml` | `version = "1.4.0"` |
| `CHANGELOG.md` | Latest entry `## 1.4.0 - 2026-07-03` |

## Evidence (site side — reported, not code-verified)

- Product site <https://www.justhireme.ai/> and secondary write-ups
  report **v1.7.0** releases (per the REA's Pass 1 / site research).
- Release assets for v1.7.0 were **not** downloaded, installed, or run
  in that pass; asset sizes/SHA256 were recorded as reported, not
  verified.

## What it means

- The release train is ahead of (or branched from) `main`, or the site
  versioning diverges from the code. The gap is **unresolved from code
  alone**.
- Every JustHireMe behaviour claim in this repo's research
  (the REA, `REA-JUSTHIREME.md`, 7 Dec 2026) is a claim about
  **v1.4.0 code**, not about v1.7.0.
- If a v1.7.0-only behaviour ever needs to be relied on, it must be
  verified against the v1.7.0 release assets or source first — not
  assumed from the site version number.

## Source

Full REA: `REA-JUSTHIREME.md` (7 Dec 2026) — §P2.2 version discrepancy;
§P2.13 "Release assets / v1.7.0: not downloaded; the v1.7.0-vs-1.4.0 gap
is unresolved from code alone".
