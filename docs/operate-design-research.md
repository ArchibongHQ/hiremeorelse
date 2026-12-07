# Operate-surface design research — HireMeOrElse (7 Dec 2026)

<!-- Owner: Peter Archibong (ArchibongHQ). Licence: AGPL-3.0. -->

## Mode first

**Operate.** The surfaces are the app UI — Dashboard, Approvals,
Tracker, Sources, Settings — where the user completes a task
(review a tailored application, approve or reject it, scan 19
tracker columns). Scanability, consistency, and native expectations
outrank expression; density is a feature. The landing page is
**Persuade** and is NOT covered here: it follows the minimal
Persuade brief only (see `landing/BRIEF.md`), and the gate scripts
were run on it as measurement only.

This is research only. No design change was made in this slice.
What follows is what was looked up, with verbatim URLs, and what
transfers — one line per transfer. Nothing here is designed from
memory alone.

## Direction (from the product, unchanged from the Phase 5 scaffold)

- **Product.** A job-search tool that finds roles, tailors a CV and
  cover letter per job, and sends nothing until the user approves it.
- **Character.** Calm, exact, a little warm.
- **World.** A paper desk: applications as stamped, filed records.
- **Moments.** The approval stamp; the fit breakdown on a card.
- **Signature.** The amber highlighter (`#FFB800`) on the one thing
  that needs a decision.

## Dribbble

- Applicant Tracking Software — Dashboard UI Design, by Sohan
  Talukder for Olack — UI/UX & Product Agency:
  https://dribbble.com/shots/27169984-Applicant-Tracking-Software-Dashboard-UI-Design
  (page text fetched 7 Dec 2026). A recruiter-side ATS dashboard:
  KPI cards (Active Scholarships, Applications, Drafts, Pending
  Reviews), an application pipeline tracker (Applied → Screening →
  Interview → Offer → Hired), an AI Match Alerts panel with
  percentage-based candidate scoring, a recent activity feed, and a
  weekly performance chart.
- ATS Software Dashboard UI Design, by Purrweb UI/UX Agency — the
  most-liked ATS shot in the search results (120 likes, ~15k views
  as crawled 7 Dec 2026). Same family: sidebar + KPI cards + tables.
- Hiring Web Platform Dashboard ATS Job Matching App SaaS UI UX, by
  Ruslan Kosinov — listed in the same results; not opened, no claim
  made about its contents beyond its title.

## Behance

- Job Seeker UI (JobLink), a seeker-side design:
  https://www.behance.net/gallery/236498655/Job-Seeker-UI
  (search snippet, 7 Dec 2026). Two core pages — the Job Dashboard
  and the Application Tracker — black & white palette, sans-serif
  with medium/bold weights, single-column grid, live application
  status (Applied, Interview, Hired), a floating "Apply" button.
- Worktail — Recruitment Management Dashboard HRM SaaS:
  https://www.behance.net/gallery/254793011/Worktail-Recruitment-Management-Dashboard-HRM-SaaS
  (search snippet, 7 Dec 2026). Funnel snapshot: five stage cards
  (Applied, Screening, Interview, Offer, Hired) with dot-matrix
  visualisations; an Open Job Positions table sortable by title,
  department, location, and applications, with a visual fill-bar
  and status tag (Open / Interviewing / Screening); a Recent
  Candidates table with one-tap actions (Schedule Interview, View
  Profile); warm, low-saturation palette with a dark contrast nav
  bar; responsive from desktop down to laptop widths.
- Breadth signal: the Behance tag search for "job application
  tracking" returns 5,000+ results
  (https://www.behance.net/search/projects/job%20application%20tracking),
  including Trackr — Job Application Tracker App and Job Tracking
  Dashboard Web App (103 appreciations, ~334 views as crawled).
  The tag page was not opened; counts are as crawled in the search
  results.

## Awwwards

- No Awwwards winner for an Operate surface was retrieved. The
  gallery is a poor guide for dense product UI: the Design Atlas
  entry for Awwwards says so directly — "It is a poor guide for
  dense product UI or conventional SaaS marketing"
  (https://atlas.justcallmebryan.com/sites/awwwards).
- What was usable is Awwwards' own site, analysed at
  https://withfudge.com/share/awwwards.com-design: one typeface
  (Inter Tight) across the site, a quiet pale stage for utility
  content, a jobs board with a filter rail of rounded dropdown
  pills plus a reset control and a small counter, and a card grid
  of equal white panels (identity row, title, copy, metadata rows,
  footer line with time and an arrow).
- Zeropact, an Awwwards nominee for simplifying dense carbon
  offsetting data (http://awwwards.com:8080/sites/zeropact) —
  noted only as an example that dense data can be simplified
  without decoration; its visuals were not reviewed.

## Mobbin — BLOCKED, recorded plainly

Mobbin's library is paywalled: free browsing is limited and full
search and flows are on the paid plan, and its search UI needs a
logged-in browser session. No Mobbin screens were retrieved in
this slice, and none are claimed. Second-hand only: the mobbin-ux
skill's reference-app list names Linear, Asana, and Todoist for
task/approval lists and Stripe, Notion, and Figma for dashboards —
recorded as a pointer for a later logged-in pass, not as retrieved
evidence.

## Dense data table (pattern reference, not a gallery)

- Dense data table, Morten A. Giraffe UI prompt library:
  https://www.mortenagiraffe.com/journal/ui-prompt-library-for-vibe-coders/08-01-dense-data-table
  (search snippet, 7 Dec 2026). "High-information rows for repeat
  desktop work": strong primary identifier column, aligned data
  types, semantic headers, meaningful sorting, quiet row actions,
  sticky headers only where useful, and "prioritize columns before
  resorting to horizontal scroll". One clear primary action;
  secondary actions visually subordinate.

## What transfers (one line each)

1. Dashboard: a KPI row plus a five-stage snapshot (Worktail stage
   cards; Dribbble pipeline tracker) — the tracker's status counts
   are the snapshot, not a new chart.
2. Tracker: sortable columns with a status tag and a fill-bar for
   fit (Worktail) — fit shows as a number plus bar, never colour
   alone.
3. Approvals: one-tap actions on the row (Worktail Recent
   Candidates) — Approve / Reject on the card, batch-approve kept
   as the bulk action.
4. Fit as a percentage with a breakdown (Dribbble AI Match Alerts)
   — the fit breakdown on the approval card is the transfer, not
   the "AI" framing.
5. Live status wording (JobLink: Applied / Interview / Hired) —
   the tracker's controlled Status vocabulary already matches; no
   new status was invented.
6. Filter rail with pills, a reset control, and a count
   (awwwards.com jobs board) — the Tracker filter row.
7. One typeface doing all the work (awwwards.com: Inter Tight) —
   supports the skill's two-family maximum; the app keeps its own
   interface family.
8. Dense table discipline (Morten pattern) — company + role as the
   strong primary identifier, aligned types, quiet row actions,
   columns prioritised before horizontal scroll.
9. Warm, low-saturation palette with a dark contrast nav (Worktail)
   — consistent with the skill's ink ramp and single amber accent;
   the house tokens win, Worktail's palette is not imported.

## What does NOT transfer

- Recruiter-side modules from the Dribbble ATS shot (messaging
  panel, ad performance, CTR/spend analytics) — HireMeOrElse is
  seeker-side; those modules answer a different job.
- Cinematic marketing moves for an ops surface: scrollytelling,
  full-screen heroes, autoplay, colour as decoration.
- Bento grids, decorative icon circles, glow, glassmorphism, and
  cards-inside-cards (the Morten pattern's anti-slop list).
- The floating "Apply" button (JobLink) — nothing in HireMeOrElse
  applies without approval; a floating apply action would
  contradict the L1 approve-each default.
