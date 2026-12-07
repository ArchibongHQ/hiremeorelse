# Live apply-URL check — 2026-12-07T09:20:53Z

Read-only GET of every real apply URL in the live-proof fixtures, classified by the engine's SSRF guard (requested URL and final URL after redirects) and tier/router.

| # | URL | HTTP | Final host | Guard (req) | Guard (final) | Tier | Route |
|---|-----|------|------------|-------------|---------------|------|-------|
| 1 | ashby #1 openai: Technical Program Manager, Compute Infrastructure | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 2 | ashby #2 openai: Research Engineer | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 3 | ashby #3 notion: Head of Global Security Assurance | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 4 | ashby #4 notion: Software Engineer, AI Connections (Developer Platform) | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 5 | ashby #5 linear: Senior / Staff Fullstack Engineer | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 6 | ashby #6 linear: Product Support Specialist, Pacific/Mountain Time | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 7 | ashby #7 ramp:  Software Engineer, Security, Cloud | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 8 | ashby #8 ramp: Account Executive | Strategic  | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 9 | ashby #9 plaid: Strategic Initiatives | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 10 | ashby #10 deliveroo: Warehouse Supervisor | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 11 | ashby #11 zapier: Sales Assist Representative | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 12 | ashby #12 zapier: Sr. Technical Account Manager | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 13 | ashby #13 webflow: Senior Software Engineer, Fullstack [Future Opening] | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 14 | ashby #14 webflow: Account Executive, EMEA (Germany) | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 15 | ashby #15 clickup: Strategic Solutions Engineer | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 16 | ashby #16 clickup: Staff Backend Engineer, Hierarchy | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 17 | ashby #17 cohere: Member of Technical Staff, Modeling | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 18 | ashby #18 cohere: Data Annotation Specialist - German Writer/Translator | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 19 | ashby #19 plaid: Senior Product Recruiter | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 20 | ashby #20 deliveroo: Site Associate - Battersea York Rd | 200 | jobs.ashbyhq.com | True | True | B | handoff |
| 21 | lever spotify: 2027 Summer Internship, Research Scientist - PhD, Content Platform (London) | 200 | jobs.lever.co | True | True | A | automate |
| 22 | lever spotify: 2027 Summer Internship, Research Scientist - PhD, Content Platform (New York City) | 200 | jobs.lever.co | True | True | A | automate |
| 23 | lever palantir: Administrative Business Partner | 200 | jobs.lever.co | True | True | A | automate |
| 24 | lever palantir: Administrative Business Partner | 200 | jobs.lever.co | True | True | A | automate |
| 25 | greenhouse boards stripe: Account Executive, AI Sales | 200 | stripe.com | True | False | A | automate |
| 26 | greenhouse absolute_url stripe: Account Executive, AI Sales | 200 | stripe.com | False | False | A | automate |
| 27 | greenhouse boards stripe: Account Executive, AI Sales | 200 | stripe.com | True | False | A | automate |
| 28 | greenhouse absolute_url stripe: Account Executive, AI Sales | 200 | stripe.com | False | False | A | automate |
| 29 | greenhouse boards datadog: AI Research Engineer - Datadog AI Research | 200 | careers.datadoghq.com | True | False | A | automate |
| 30 | greenhouse absolute_url datadog: AI Research Engineer - Datadog AI Research | 200 | careers.datadoghq.com | False | False | A | automate |
| 31 | greenhouse boards datadog: AI Research Scientist - Datadog AI Research | 200 | careers.datadoghq.com | True | False | A | automate |
| 32 | greenhouse absolute_url datadog: AI Research Scientist - Datadog AI Research | 200 | careers.datadoghq.com | False | False | A | automate |
| 33 | greenhouse boards airbnb: Account Executive (Hotels) | 200 | careers.airbnb.com | True | False | A | automate |
| 34 | greenhouse absolute_url airbnb: Account Executive (Hotels) | 200 | careers.airbnb.com | False | False | A | automate |
| 35 | greenhouse boards airbnb: AirCover Specialist, Claims Experience | 200 | careers.airbnb.com | True | False | A | automate |
| 36 | greenhouse absolute_url airbnb: AirCover Specialist, Claims Experience | 200 | careers.airbnb.com | False | False | A | automate |
| 37 | greenhouse boards lyft: Accountant, Lease & Fleet | 200 | app.careerpuck.com | True | False | A | automate |
| 38 | greenhouse absolute_url lyft: Accountant, Lease & Fleet | 200 | app.careerpuck.com | False | False | A | automate |
| 39 | greenhouse boards lyft: Accountant, Lease & Fleet | 200 | app.careerpuck.com | True | False | A | automate |
| 40 | greenhouse absolute_url lyft: Accountant, Lease & Fleet | 200 | app.careerpuck.com | False | False | A | automate |
| 41 | greenhouse boards coinbase: Acceleration Programs Intern | ERR |  | True | True | A | automate |
| 42 | greenhouse absolute_url coinbase: Acceleration Programs Intern | 403 | www.coinbase.com | False | False | A | automate |
| 43 | greenhouse boards coinbase: Accounting Intern | ERR |  | True | True | A | automate |
| 44 | greenhouse absolute_url coinbase: Accounting Intern | 403 | www.coinbase.com | False | False | A | automate |
| 45 | control: http-scheme | 404 | jobs.ashbyhq.com | False | True | B | handoff |
| 46 | control: linkedin | 404 | www.linkedin.com | False | False | unknown | handoff |
| 47 | control: indeed | 401 | www.indeed.com | False | False | unknown | handoff |
| 48 | control: localhost | ERR |  | False | False | B | handoff |
| 49 | control: ip-literal | ERR |  | False | False | B | handoff |
| 50 | control: nonstandard-port | ERR |  | False | False | A | automate |
| 51 | control: userinfo | ERR |  | False | False | A | automate |
| 52 | control: unknown-host | ERR |  | False | False | B | handoff |

Guard `False` on the REQUESTED url means the engine refuses before any browser launches. Guard `False` on the FINAL url means the engine would refuse after navigation (the post-redirect re-check): the page loads for a human, but the engine will not fill or submit it.
Route `handoff` for Ashby is the closed test-matrix gate (expected until the matrix passes). Route is the tier decision only — it never overrides a refused guard.
Note the Greenhouse pattern: `boards.greenhouse.io` job URLs 302 to the company's own career site for embedded-board companies, so the post-navigation guard refuses them. The engine must be fed a Greenhouse-hosted apply URL that stays on an allowlisted host (or the guard design must change).

## Follow-up probe: which Greenhouse boards stay on-allowlist?

The 10 boards URLs above all 302 to the company's own career site.
A second probe (same day, same guard) checked 10 more Greenhouse boards
via `boards.greenhouse.io/{slug}/jobs/{first_id}`:

| Board | Final host | Guard (final) |
|---|---|---|
| figma | job-boards.greenhouse.io | True |
| airtable | job-boards.greenhouse.io | True |
| gitlab | job-boards.greenhouse.io | True |
| twilio | job-boards.greenhouse.io | True |
| reddit | job-boards.greenhouse.io | True |
| okta | www.okta.com | False |
| asana | asana.com | False |
| dropbox | (connection reset — RemoteDisconnected) | n/a |
| hubspot | (no Greenhouse board — API 404) | n/a |
| zendesk | (no Greenhouse board — API 404) | n/a |

Reading: Greenhouse has two board shapes. Hosted-board companies
(Figma, Airtable, GitLab, Twilio, Reddit) redirect `boards.` to
`job-boards.greenhouse.io`, which IS allowlisted — the engine's
post-navigation guard passes and Tier A automation can proceed there.
Embedded-board companies (Stripe, Datadog, Airbnb, Lyft, Okta, Asana)
redirect to their own career site, which is NOT allowlisted — the
engine refuses after navigation. Dropbox/Coinbase reset plain-HTTP
connections (urllib); a browser may behave differently, unverified.
Consequence: the discovery adapter must hand the engine a URL that
stays on an allowlisted host; `absolute_url` and embedded-board
`boards.` URLs do not qualify.
