# Nigeria boards probe — findings (transcribed, not yet verified on disk)

Source: Phase 1 builder's status report on HOLD, 7 Dec 2026 ~02:40 WAT.
Probe done 7 Dec 2026 ~02:37–02:38 WAT via `browser.search` / `browser.open` only
(homepages, robots.txt, terms pages). No code was written from these findings.
This file was transcribed by the coordinator from the builder's handoff so the
findings are not lost; re-verify each claim live before any build decision.
**Re-verified live 7 Dec 2026 ~10:15 WAT** (seed-list slice; see the
"Re-verification" section at the end — every claim below still holds).

## Jobberman — do NOT crawl
- No public API/RSS for jobs (only a Youth Engagement blog feed).
- `api.jobberman.com` serves server-rendered search HTML (e.g. 10,743 jobs listed), not a documented API.
- Cloudflare in front (`/cdn-cgi/` in robots.txt).
- ToS bans scraping explicitly — Terms revised April 2025, clause 22: no "data mining, robots, screen scraping, or similar automated data gathering…" without prior written approval.
- robots.txt disallows `/api/`, `/job/`, `/*page=*` (allows pages 2–10 only).
- Recommendation: manual link-out + JSearch coverage, or paid third-party actor (Apify ~$0.0015/job) as Tier C.

## MyJobMag — least hostile of the three
- No public API for job seekers (the "XML Feed" is employer-facing, for employers to push jobs out). No job RSS.
- Homepage loads cleanly, no bot-wall observed; dates are day-only ("05 December").
- ToS (revised 01/06/2012, stale) contains no scraping ban — notably "You have the right to redistribute the service (alerts) we send to you" — but robots.txt disallows all query strings (`/*?`, `/search/jobs?*`).
- Recommendation: link-out + JSearch now; optional low-volume robots-respecting pilot only with explicit acceptance of the risk.

## HotNigerianJobs — Tier D for direct crawl
- No public API/RSS (Job Board Atlas, checked 2026-11-09: "API status unknown").
- Techmap (RapidAPI) sells a normalised feed including it (free BASIC: 100 queries/mo, up to 1,000 jobs/mo).
- Cloudflare-managed robots.txt allows `User-agent: * /` (`Content-Signal: search=yes, ai-train=no`); homepage loads fine.
- ToS bans scraping explicitly — clause 24 mirrors Jobberman's wording (no data mining/robots/screen scraping without prior written approval); clause 23 bans copying/republishing.
- Recommendation: Tier D for direct crawl (ToS governs over permissive robots.txt); coverage via JSearch or Techmap paid feed, plus manual link-out.

## Also confirmed
- No evidence found anywhere for the "HiringCafe covers 3,000+ Nigerian roles" claim — not repeated anywhere in the probe.

## Re-verification — 7 Dec 2026 ~10:15 WAT (seed-list slice)
Re-checked live (single GETs with a browser User-Agent on the homepages and
robots.txt files; terms pages via search-crawled copies dated 4–6 days ago).
No job data was fetched and no scraper was run. Every claim above still holds:

- **Jobberman** — homepage 200 (641 KB, no bot-wall on a plain request);
  robots.txt unchanged (`/api/`, `/job/`, `/*page=*` disallowed, pages 2–10
  allowed only, `/cdn-cgi/` present); Terms still "Revised: April, 2025"
  with clause 22's scraping ban verbatim
  (`https://www.jobberman.com/terms`, crawled 5 days ago). Do NOT crawl.
- **MyJobMag** — homepage 200 (120 KB); robots.txt byte-identical to the
  probe (`/search/jobs?*`, `/*?` and the same account-page disallows);
  Terms still "Revised: 01/06/2012" with no scraping ban and the
  redistribution right (`https://www.myjobmag.com/terms`, crawled 4 days
  ago). Link-out + JSearch; no scraping pilot.
- **HotNigerianJobs** — homepage 200 (252 KB); robots.txt still
  Cloudflare-managed, `User-agent: *` with `Allow: /` and
  `Content-Signal: search=yes,ai-train=no,use=reference` (the
  `use=reference` token is new since the probe — the `search=yes,
  ai-train=no` pair is unchanged); Terms still carry clause 24's scraping
  ban and clause 23's no-copy rule
  (`https://www.hotnigerianjobs.com/hotfacts/etos/`, crawled 6 days ago).
  ToS governs over the permissive robots.txt — Tier D for direct crawl.
- `api.jobberman.com` was NOT re-probed: the ToS ban is explicit and the
  prior finding (server-rendered search HTML, ~10,743 jobs) stands as is;
  nothing in the recommendations depends on the current count.

Recommendations unchanged: link-out + JSearch coverage for all three;
paid third-party feed (Apify / Techmap) only as Tier C/D where noted.
