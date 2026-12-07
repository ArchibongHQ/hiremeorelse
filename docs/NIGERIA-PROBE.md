# Nigeria boards probe — findings (transcribed, not yet verified on disk)

Source: Phase 1 builder's status report on HOLD, 7 Dec 2026 ~02:40 WAT.
Probe done 7 Dec 2026 ~02:37–02:38 WAT via `browser.search` / `browser.open` only
(homepages, robots.txt, terms pages). No code was written from these findings.
This file was transcribed by the coordinator from the builder's handoff so the
findings are not lost; re-verify each claim live before any build decision.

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
