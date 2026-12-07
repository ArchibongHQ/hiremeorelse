# HireMeOrElse — Phase 1: Discovery + Gate

Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0.

Phase 1 of HireMeOrElse (PRD v2.0 Final, Plan v2.0): discover roles from
official ATS feeds and community sources, run a deterministic quality
gate **before any LLM call**, rank the survivors with an explainable
fit score, and schedule the whole loop. Stdlib Python only — no pip
installs, no new dependencies.

## Layout

```
p1-discovery/
├── discovery/               # the package
│   ├── __init__.py          # package contract + exports
│   ├── models.py            # JobPosting, UserProfile, text helpers
│   ├── http_client.py       # stdlib urllib client (retries, 429/5xx)
│   ├── greenhouse.py        # Tier A adapters (one module per source)
│   ├── lever.py  ashby.py  workday.py  smartrecruiters.py
│   ├── workable.py  recruitee.py  personio.py  breezy.py
│   ├── feeds.py             # Tier B: RSS/Atom + Hacker News "Who is Hiring"
│   ├── jsearch.py           # Tier B: JSearch via RapidAPI (keyed)
│   ├── linkout.py           # Tier D guard + manual deep links
│   ├── registry.py          # adapter registry, seed list, health log
│   ├── gate.py              # deterministic quality gate + rejection log
│   ├── ranking.py           # five-signal explainable fit ranking
│   └── scheduler.py         # 6h cadence, dedup, run loop
├── tests/                   # stdlib unittest suite (no live network)
├── seed_list.example.json   # employer seed list format (5 boards)
├── NIGERIA-PROBE.md         # Nigeria boards probe (7 Dec 2026)
└── README.md                # this file
```

## Adapter contract

Every adapter follows the same shape (see `discovery/__init__.py`):

```python
fetch(board, http_get=None) -> list[JobPosting]
parse(payload, board) -> list[JobPosting]   # pure, no network
```

`board` identifies the employer board, e.g. `{"slug": "stripe"}` for
Greenhouse or `{"tenant": "nvidia", "shard": "wd5", "site": "NVIDIA"}`
for Workday. `http_get` is an injectable `(url, headers=None, data=None,
method="GET") -> bytes` so tests never touch the network; when omitted,
the stdlib client in `discovery/http_client.py` is used. All adapters
send a real browser-style User-Agent (Ashby 403s the default
Python-urllib UA).

## Source tiers (PRD §5, Plan §5)

| Tier | Sources | How |
|------|---------|-----|
| **A** — official ATS feeds, no auth | Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable, Recruitee, Personio, Breezy | Public JSON/XML endpoints, live-probed 200 OK 7 Dec 2026. Coverage = the employer seed list (~600 employers ≈ 350k roles). |
| **B** — RSS / keyed feeds | RSS/Atom feeds, Hacker News "Who is Hiring", JSearch | `feeds.py` parses RSS 2.0 + Atom with stdlib `xml.etree`; HN via the public Algolia API (no HTML scraping). `jsearch.py` wraps Google for Jobs via RapidAPI — the **only** route to LinkedIn/Indeed/Glassdoor listings, labelled by publisher (`jsearch:linkedin`, …). |
| **C** — paid actor / manual only | Wellfound, YC Work at a Startup, HiringCafe | Manual deep link only. HiringCafe is never a crawl source (Terms 27 Oct 2026: personal use only; robots.txt disallows `?searchState=` / `?page=`). |
| **D** — do not automate | LinkedIn, Indeed, Glassdoor, ZipRecruiter, Monster, Dice, Otta, iCIMS/Taleo | **Never crawled.** `linkout.py` raises `TierDGuardError` on any crawl attempt and builds manual deep links instead (LinkedIn's `f_TPR=r86400` past-24h parameter is deep-link only, never a crawl parameter). |

## Quality gate (`gate.py`)

Runs before any LLM call. Rejects, each with a logged reason
(`rejections.jsonl` under the data dir):

- No apply URL; apply URL 404 or redirecting to a generic careers page
  (live check via `check_apply_url_full`, injectable).
- Freshness rings (D4 as amended): **ring 0** <24h (top of the
  auto-queue; date-only feeds count as "today"), **ring 1** 1–7 days
  (auto-queue), **ring 2** 8–30 days (**passes** the gate but is manual
  browse only, ghost-risk "Suspect"). Over 30 days dropped; undated
  fails closed; future-dated >1 day rejected.
- Thin content: <200 words.
- Red flags: unpaid, commission-only, "no budget", "homework",
  "exposure" (phrase-bound, so "exposure to AWS" does not trip it),
  pay-for-equipment, pay-to-apply.
- Seniority mismatch: senior/lead/principal vs entry/junior target and
  vice versa (gap ≥2 levels), unless the user overrides.
- Missing company context.

## Ranking (`ranking.py`)

Five signals (PRD §6). Weights: role 15 / stack 20 / proof 18 /
seniority 20 / logistics 12 / semantic 15 (sum 100). Hard caps:
wrong-field 15, seniority 30/38/45/48, stack 42/52, thin 68 (caps are
applied **after** the freshness multiplier, so a cap is a cap).
Freshness boost: <24h ×1.10. Feedback: thumbs up/down, idempotent,
±9 per thumb, max delta ±18. Optional LLM evaluation only for leads
≥60, clamped to ±5. Bands: 90–100 excellent, 76–89 strong,
60–75 plausible, 40–59 weak, 0–39 wrong field. Tailor bar 76, show
bar 45.

`score()` returns a `FitScore` with per-dimension scores, caps applied,
feedback/LLM deltas, and the semantic backend — the approval UI shows
this breakdown; scores are never opaque.

**Vector similarity:** the embedding function is an injected callable
(`embed(text) -> list[float]`). The real backend is
`discovery/embeddings.py` — local ONNX `all-MiniLM-L6-v2` (384-dim,
mean-pooled, L2-normalised; `pip install hiremeorelse[vector]`, model
downloaded once to `~/.hiremeorelse/models/`) — passed to `score()` as
`embed=load_embedder()`, which reports `semantic_backend="embedding"`.
`discovery/vector_store.py` persists those vectors in a local LanceDB
table (`~/.hiremeorelse/vectors.lancedb/`) for nearest-lead search.
With no real embedder (deps or model missing), the module degrades
honestly to a labelled 384-dim hash fallback
(`semantic_backend="hash-fallback"`). LanceDB is optional and **not**
required — ranking itself scores in memory.

## Scheduler + dedup (`scheduler.py`)

- Cadence: every 6h per source; top-50 employers 4×/day (6h interval),
  other boards 2×/day (12h interval) — both inside the PRD's stated
  ranges. The scheduler is a plain `run()` call; the host's cron /
  launchd invokes it on that cadence.
- Dedup: canonical URL (strip tracking params, sort remainder, drop
  fragment) → MD5, first 16 hex chars, as the lead ID; plus a
  company/title fingerprint for re-posts under a new URL.
- State lives under `~/.hiremeorelse/` (or `$HIREMEORELSE_DATA_DIR`):
  `scheduler_state.json`, `seen_leads.json`, `rejections.jsonl`.

## JSearch key handling (`jsearch.py`)

- Key from the environment only: `JSEARCH_API_KEY` (preferred) or
  `RAPIDAPI_KEY`. Never hardcoded, never written to disk, logs, or the
  response cache (a test asserts no key string appears in any file
  under the state dir).
- Free tier enforced locally: 200 requests/month counter
  (`jsearch_usage.json`); responses cached on disk (6h TTL) so a
  repeated query costs zero requests.

## Nigeria boards

Per `NIGERIA-PROBE.md` (probe 7 Dec 2026, needs live re-verification
before any build decision changes):

- **Jobberman** — link-out + JSearch coverage, **never crawled**
  (ToS Apr 2025 cl. 22 bans scraping; Cloudflare in front).
- **HotNigerianJobs** — link-out + JSearch coverage, **never crawled**
  (ToS cl. 24 bans scraping; Techmap RapidAPI feed is the paid route).
- **MyJobMag** — link-out + JSearch now; **no scraping pilot** (no
  explicit risk acceptance on file).
- No scraper exists for any of the three in this codebase, and none
  may be added without a fresh live probe + explicit risk acceptance.
- The "HiringCafe covers 3,000+ Nigerian roles" claim is unverified
  and is not repeated anywhere in the code.

See `discovery/linkout.py` (`NIGERIA_BOARDS`, `nigeria_linkouts()`)
and `discovery/jsearch.py` (`search_nigeria()`).

## Seed list

`seed_list.example.json` shows the format:
`[{"source": "greenhouse", "board": {"slug": "stripe", "company": "Stripe"}, "top50": true}, …]`.
Load it with `registry.load_seed_list()` / `register_seed_list()`.
The real seed list is `data/seed_employers.json` — 599 boards, 50 top-50,
validated live 7 Dec 2026 (see `docs/seed-list-validation.md` for the
per-board report and `data/seed_candidates.json` for every candidate
probed; `scripts/validate_seed_list.py` re-runs the probe).
Estimated coverage ~352k open roles. All nine Tier A ATS ship, including
Recruitee (45 boards) and Breezy (43) — their adapters were fixed the
same day for real payload shapes (bool `remote`, dict location/company,
`name` title) — and Ashby boards with dotted slugs (kraken.com,
mistral.ai), which the adapter always accepted; the probe script's
raw-probe workaround for them is removed.

## Tests

```bash
cd p1-discovery
python3 -m unittest discover -s tests -v
```

107 tests, all passing (0.07s). No live network in tests: adapters are
tested against local fixtures, fetchers against stub `http_get`,
JSearch against a stub RapidAPI response. Coverage: every gate
rejection reason, freshness rings, ranking weights/caps/bands/feedback
delta/LLM clamp, dedup (canonical URL, lead ID, fingerprint, seen
store persistence), Tier D guard, JSearch key/budget/cache behaviour,
registry health (degraded after 3 failures, recovery), scheduler run
loop, and each Tier A adapter's parser.

## Open items (not Phase 1)

- Employer seed list at real scale — DONE 7 Dec 2026:
  `data/seed_employers.json` (599 boards, 50 top-50, ~352k roles;
  `docs/seed-list-validation.md`).
- Workable parser shape: re-verified live 7 Dec 2026 against 49 real
  boards fetched through the adapter (45 with jobs, 4 empty) — the
  jobs-array shape parses; the caution in `workable.py` can be retired
  when the adapter is next touched.
- Breezy: DONE 7 Dec 2026 — the adapter now parses the real customer
  shape (`location`/`company` dicts, title in `name`); all 43 boards
  ship in the seed list, one (American Logistics Authority) in the
  top-50. The demo board from the 7 Dec probe is gone (404).
- Real embedding backend (local ONNX `all-MiniLM-L6-v2`) + LanceDB
  wiring — LANDED (vector-latex slice, 7 Dec 2026):
  `discovery/embeddings.py` (`load_embedder()`, real 384-dim vectors,
  semantic-signal test proves they carry meaning) and
  `discovery/vector_store.py` (local LanceDB, add/search/upsert).
  Enable with `pip install hiremeorelse[vector]`; the hash fallback
  remains the honest default without it.
- Live apply-URL checking in the scheduler run (pass
  `url_checker=gate.check_apply_url_full`); the default run checks
  only for an empty URL.
- Nigeria boards: live re-verification of the probe before any change
  to their link-out-only status — DONE 7 Dec 2026 ~10:15 WAT, all
  claims still hold (see `docs/NIGERIA-PROBE.md`, Re-verification).
