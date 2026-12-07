# Seed-list validation report

Generated: 2026-12-07 10:30 WAT (Africa/Lagos).
Candidates probed: 665. Seed list: 506 boards (50 top-50).
Estimated open roles covered: ~328,007 (dataset snapshot counts where available, else live probe counts/totals — an estimate, not a live census).

## Summary by status

| Status | Count | Meaning |
|---|---|---|
| adapter-blocked | 93 | feed live, repo adapter cannot fetch it (see note) |
| empty-unvalidated | 1 | SmartRecruiters 200 + empty — unknown looks identical |
| error | 1 | transient failure (timeout / 5xx); re-probe before adding |
| unvalidated | 64 | board does not resolve (404 / bad payload / DNS) |
| valid-empty | 7 | live feed, 0 jobs right now (kept in the seed list) |
| validated | 499 | live feed, >= 1 job via the repo adapter |

## Summary by source

| Source | validated | valid-empty | unvalidated | empty-unv. | adapter-blocked | oversize | error |
|---|---|---|---|---|---|---|---|
| ashby | 108 | 1 | 6 | 0 | 5 | 0 | 0 |
| breezy | 0 | 0 | 0 | 0 | 43 | 0 | 0 |
| greenhouse | 157 | 1 | 48 | 0 | 0 | 0 | 0 |
| lever | 43 | 0 | 5 | 0 | 0 | 0 | 0 |
| personio | 43 | 0 | 1 | 0 | 0 | 0 | 0 |
| recruitee | 0 | 0 | 0 | 0 | 45 | 0 | 0 |
| smartrecruiters | 47 | 0 | 0 | 1 | 0 | 0 | 0 |
| workable | 45 | 4 | 0 | 0 | 0 | 0 | 0 |
| workday | 56 | 1 | 4 | 0 | 0 | 0 | 1 |

## Method

- Candidates: top-40 boards per platform by open jobs from the storesignalhq/ats-job-boards directory (CC BY 4.0, snapshot 2026-12-04), plus curated employer names resolved against it, plus Workday triples from the public ApplyPilot employer registry and live myworkdayjobs.com job URLs, plus a small manual list (see `data/seed_candidates.json`, `provenance` per entry).
- Each board was probed live through the repo's Tier A adapter (Greenhouse / Lever with an EU-host retry on 404; Workday one page plus a limit-1 total; SmartRecruiters one page; Recruitee, Breezy and Ashby dotted slugs by raw probe because the repo adapter cannot fetch them — see Blockers).
- A board that did not resolve is reported as unvalidated, never re-guessed under another slug.
- `top50` marks the 50 seed boards with the most open roles (dataset count where available, else live probe count).

## Blockers (boards validated at the feed level but NOT shippable)

- **Checkout.com** (ashby/checkout.com): adapter-blocked — feed live with 165 jobs; repo board-field validator rejects '.' in slug
- **Kraken** (ashby/kraken.com): adapter-blocked — feed live with 46 jobs; repo board-field validator rejects '.' in slug
- **Mistral.ai** (ashby/mistral.ai): adapter-blocked — feed live with 287 jobs; repo board-field validator rejects '.' in slug
- **Monday.com** (ashby/monday.com): adapter-blocked — feed live with 131 jobs; repo board-field validator rejects '.' in slug
- **Rivianvw.tech** (ashby/rivianvw.tech): adapter-blocked — feed live with 168 jobs; repo board-field validator rejects '.' in slug
- **ASB Freight Co.** (breezy/asb-freight-co): adapter-blocked — feed live with 150 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Alchemy Financial Group** (breezy/alchemy-financial-group): adapter-blocked — feed live with 183 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **American Logistics Authority** (breezy/american-logistics-authority): adapter-blocked — feed live with 2760 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Beacon Inspection** (breezy/beacon-inspection): adapter-blocked — feed live with 121 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Bitdeer Technologies Group** (breezy/bitdeer): adapter-blocked — feed live with 126 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Blue Sky Hospitality Solutions** (breezy/blue-sky-hospitality-solutions): adapter-blocked — feed live with 175 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Busha** (breezy/busha): adapter-blocked — feed live with 8 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **CENSUS SA** (breezy/census): adapter-blocked — feed live with 13 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Caring Senior Service** (breezy/caring): adapter-blocked — feed live with 251 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Chess Wizards** (breezy/chess-wizards): adapter-blocked — feed live with 254 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Comprehensive Rehab Consultants** (breezy/comprehensive-rehab-consultants): adapter-blocked — feed live with 211 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Dentsu Creative (MKTG)** (breezy/mktg): adapter-blocked — feed live with 203 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **DrHouse, Inc.** (breezy/drhouse-inc): adapter-blocked — feed live with 227 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Ensemble Performing Arts** (breezy/ensemble-performing-arts): adapter-blocked — feed live with 169 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Everstar** (breezy/everstar): adapter-blocked — feed live with 395 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Family Resource Home Care** (breezy/family-resource-home-care): adapter-blocked — feed live with 295 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Gold Care Homes** (breezy/gold-care-homes): adapter-blocked — feed live with 171 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Haystack** (breezy/hstk): adapter-blocked — feed live with 1 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Home Genius Exteriors** (breezy/home-genius-exteriors): adapter-blocked — feed live with 425 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **ISMIRA RECRUITMENT AGENCY** (breezy/ismira): adapter-blocked — feed live with 393 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **KARE** (breezy/kare): adapter-blocked — feed live with 436 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **KMG Prestige** (breezy/kmg-prestige): adapter-blocked — feed live with 185 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Kimmel & Associates** (breezy/kimmel-associates): adapter-blocked — feed live with 515 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **MTM LLC** (breezy/mtm-llc): adapter-blocked — feed live with 88 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Meron Financial Agency** (breezy/meron-financial-agency): adapter-blocked — feed live with 250 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **National Assemblers** (breezy/national-assemblers-inc): adapter-blocked — feed live with 236 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Prep Academy Tutors** (breezy/prep-academy-tutors): adapter-blocked — feed live with 337 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Reiss** (breezy/reiss): adapter-blocked — feed live with 224 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Rinvio** (breezy/rinvio): adapter-blocked — feed live with 312 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **SRS Merchandising** (breezy/srs-merchandising): adapter-blocked — feed live with 274 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Sage Haus** (breezy/sage-haus): adapter-blocked — feed live with 313 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Salmonjobs** (breezy/salmonjobs): adapter-blocked — feed live with 149 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Salt City Trucking** (breezy/salt-city-trucking): adapter-blocked — feed live with 272 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Seek Now** (breezy/seeknow): adapter-blocked — feed live with 130 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Small Potato Trucking** (breezy/small-potato-trucking): adapter-blocked — feed live with 275 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Surge Staffing** (breezy/surge): adapter-blocked — feed live with 244 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **TalentMovers** (breezy/talentmovers): adapter-blocked — feed live with 131 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Terrestris Global Solutions** (breezy/terrestris-global-solutions): adapter-blocked — feed live with 156 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **ThirdChannel** (breezy/thirdchannel-inc): adapter-blocked — feed live with 796 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Trueline** (breezy/trueline): adapter-blocked — feed live with 167 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Turner Mining Group** (breezy/turner-mining-group): adapter-blocked — feed live with 204 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Vanguard-IP** (breezy/vanguard-ip): adapter-blocked — feed live with 294 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Zifty** (breezy/zifty): adapter-blocked — feed live with 127 jobs; repo adapter crashes on real payloads (location/company are dicts, title is `name`, not `position`)
- **Arc** (recruitee/vacancies): adapter-blocked — feed live with 5 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Arsipa GmbH** (recruitee/arsipa): adapter-blocked — feed live with 138 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Avedo - Eine Marke der Ströer X GmbH** (recruitee/avedo): adapter-blocked — feed live with 148 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Baker Tilly (Netherlands) B.V.** (recruitee/bakertilly): adapter-blocked — feed live with 132 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Ballast Nedam** (recruitee/ballastnedam): adapter-blocked — feed live with 144 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Bikeshift** (recruitee/bikeshift): adapter-blocked — feed live with 136 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Boulangerie Ange** (recruitee/boulangerieange): adapter-blocked — feed live with 268 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Careyn** (recruitee/careyn): adapter-blocked — feed live with 318 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Clay Hospitality** (recruitee/clay): adapter-blocked — feed live with 13 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Conclusion Services B.V.** (recruitee/conclusion): adapter-blocked — feed live with 134 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Die Grenze BV** (recruitee/diegrenze): adapter-blocked — feed live with 155 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Dura Vermeer** (recruitee/duravermeer): adapter-blocked — feed live with 383 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **EWOR GmbH** (recruitee/eworgmbh): adapter-blocked — feed live with 500 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Florence** (recruitee/florence): adapter-blocked — feed live with 171 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **GGZ Rivierduinen** (recruitee/rivierduinen): adapter-blocked — feed live with 183 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **GGz Breburg** (recruitee/ggzbreburg): adapter-blocked — feed live with 130 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **GGz Centraal** (recruitee/ggzcentraal): adapter-blocked — feed live with 286 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Huawei Technologies Canada Co., Ltd.** (recruitee/huaweicanada): adapter-blocked — feed live with 189 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Hudson Manpower** (recruitee/hudsonmanpower): adapter-blocked — feed live with 194 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Kenniscentrum Sociaal Domein** (recruitee/kenniscentrumsociaaldomein): adapter-blocked — feed live with 192 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Koninklijke Sportfondsen Nederland B.V.** (recruitee/koninklijkesportfondsennederlandbv): adapter-blocked — feed live with 152 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Kruger NearShore LLC - Rekluti** (recruitee/easyapplyrekluti): adapter-blocked — feed live with 247 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Kruger NearShore LLC - Rekluti** (recruitee/easyapplyrimutee): adapter-blocked — feed live with 247 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **L'Univers NOZ** (recruitee/nozrecrute): adapter-blocked — feed live with 152 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Nord-Ostsee Automobile** (recruitee/nordostseeautomobile): adapter-blocked — feed live with 127 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **PHW-Gruppe** (recruitee/phw): adapter-blocked — feed live with 214 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **PIA Group Nederland** (recruitee/piagroupnetherlands): adapter-blocked — feed live with 135 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **RTL** (recruitee/rtl): adapter-blocked — feed live with 4 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Ritter von Gral GmbH** (recruitee/rittervongralgmbh): adapter-blocked — feed live with 125 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Stichting Kwintes** (recruitee/stichtingkwintes): adapter-blocked — feed live with 107 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Tab med GmbH** (recruitee/tabmed): adapter-blocked — feed live with 293 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **TechBiz Global GmbH** (recruitee/techbizglobal): adapter-blocked — feed live with 227 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Tether Operations Limited** (recruitee/tether): adapter-blocked — feed live with 188 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Thuisgenoten** (recruitee/werkenbijthuisgenoten): adapter-blocked — feed live with 132 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **TransPerfect** (recruitee/tgs): adapter-blocked — feed live with 809 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **TransPerfect** (recruitee/transperfect): adapter-blocked — feed live with 809 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **TransPerfect** (recruitee/transperfect4): adapter-blocked — feed live with 809 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **VDK Groep B.V.** (recruitee/vdkgroep): adapter-blocked — feed live with 719 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **Vebego Facility Services Germany** (recruitee/vebegofacilityservices3): adapter-blocked — feed live with 89 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **VluchtelingenWerk | Vrijwilligers** (recruitee/vluchtelingenwerkvrijwilligers): adapter-blocked — feed live with 292 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **aaff B.V.** (recruitee/aaff): adapter-blocked — feed live with 333 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **bunq** (recruitee/bunq): adapter-blocked — feed live with 16 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **cbs Corporate Business Solutions GmbH** (recruitee/cbsconsulting): adapter-blocked — feed live with 201 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **deCircle** (recruitee/decircletalentpartner): adapter-blocked — feed live with 252 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())
- **zara** (recruitee/zara): adapter-blocked — feed live with 8 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip())

## Per-board results

| Company | Source | Board | Status | Jobs seen | Dataset jobs | Seconds | Note |
|---|---|---|---|---|---|---|---|
| 1password | ashby | 1password | validated | 72 | 81 | 7.69 |  |
| Airapps | ashby | airapps | validated | 499 | 498 | 4.47 |  |
| Airbyte | ashby | airbyte | validated | 11 | 14 | 6.89 |  |
| Airwallex | ashby | airwallex | validated | 521 | 483 | 6.38 |  |
| Alchemy | ashby | alchemy | validated | 15 | 19 | 6.29 |  |
| Allarahealth | ashby | allarahealth | validated | 409 | 437 | 5.06 |  |
| Alpacahealth | ashby | alpacahealth | validated | 429 | 424 | 4.9 |  |
| Amplitude | ashby | Amplitude | validated | 52 | 48 | 7.62 |  |
| Andela | ashby | andela | validated | 1 | 6 | 6.41 |  |
| Ankorstore | ashby | Ankorstore | validated | 1 | 1 | 4.7 |  |
| Anyone Ai | ashby | anyone-ai | validated | 230 | 227 | 6.74 |  |
| Anyscale | ashby | anyscale | validated | 24 | 24 | 8.07 |  |
| Applied | ashby | applied | validated | 321 | 325 | 6.31 |  |
| Assemble | ashby | assemble | validated | 1 | 1 | 5.33 |  |
| Astronomer | ashby | astronomer | validated | 23 | 20 | 6.5 |  |
| Attio | ashby | attio | validated | 23 | 22 | 6.65 |  |
| Away | ashby | away | validated | 17 | 32 | 7.69 |  |
| Babbel | ashby | babbel | validated | 9 | 10 | 5.42 |  |
| Base Power | ashby | base-power | validated | 207 | 194 | 3.96 |  |
| Baseten | ashby | baseten | validated | 114 | 102 | 8.79 |  |
| Ben | ashby | Ben | validated | 7 | 4 | 6.97 |  |
| Bjakcareer | ashby | bjakcareer | validated | 1579 | 3156 | 10.68 |  |
| Braintrust | ashby | Braintrust | validated | 37 | 32 | 7.41 |  |
| Buffer | ashby | buffer | validated | 2 | 2 | 6.66 |  |
| Bun | ashby | bun | unvalidated | 0 | None | 6.02 | Ashby board not found: bun |
| Capchase | ashby | capchase | validated | 10 | 7 | 4.77 |  |
| Checkout.com | ashby | checkout.com | adapter-blocked | 165 | 172 | 8.11 | feed live with 165 jobs; repo board-field validator rejects '.' in slug |
| Circle | ashby | circle | validated | 3 | 4 | 5.0 |  |
| Clearco | ashby | clearco | validated | 4 | 6 | 5.23 |  |
| Clera | ashby | Clera | validated | 275 | 257 | 5.79 |  |
| Clerk | ashby | clerk | validated | 2 | 2 | 7.1 |  |
| Clickhouse | ashby | clickhouse | validated | 216 | 205 | 6.73 |  |
| Clickup | ashby | clickup | validated | 51 | 46 | 7.54 |  |
| Close | ashby | Close | validated | 3 | 3 | 6.96 |  |
| Coder | ashby | Coder | validated | 29 | 28 | 8.11 |  |
| Cohere | ashby | cohere | validated | 112 | 121 | 8.96 |  |
| Contra | ashby | contra | validated | 7 | 7 | 7.06 |  |
| Crusoe | ashby | Crusoe | validated | 295 | 318 | 5.54 |  |
| Cursor | ashby | Cursor | unvalidated | 0 | 99 | 5.58 | Ashby board not found: Cursor |
| Drata | ashby | drata | validated | 3 | 23 | 5.75 |  |
| Eigen Labs | ashby | eigen-labs | validated | 1 | 1 | 6.25 |  |
| Elevenlabs | ashby | elevenlabs | validated | 93 | 128 | 9.61 |  |
| Enpal | ashby | enpal | validated | 191 | 173 | 4.69 |  |
| Fira Health | ashby | fira-health | validated | 270 | 243 | 6.12 |  |
| Fluidstack | ashby | fluidstack | validated | 227 | 252 | 8.58 |  |
| Formenergy | ashby | formenergy | validated | 187 | 210 | 6.82 |  |
| Framer | ashby | framer | unvalidated | 0 | None | 5.51 | Ashby board not found: framer |
| Fullstory | ashby | fullstory | validated | 13 | 11 | 7.3 |  |
| Gimlet | ashby | gimlet | validated | 18 | 17 | 6.98 |  |
| Hadrian Automation | ashby | hadrian-automation | validated | 196 | 174 | 5.81 |  |
| Halter | ashby | halter | validated | 251 | 268 | 7.94 |  |
| Harmattan Ai | ashby | harmattan-ai | validated | 198 | 168 | 5.95 |  |
| Harvey | ashby | harvey | validated | 368 | 388 | 6.98 |  |
| Hex | ashby | hex | validated | 45 | None | 6.84 |  |
| Hopper | ashby | hopper | validated | 36 | 17 | 6.33 |  |
| Horizon3ai | ashby | horizon3ai | validated | 203 | 200 | 7.49 |  |
| Iceye | ashby | iceye | validated | 198 | 199 | 7.89 |  |
| KAYAK | ashby | KAYAK | validated | 42 | 47 | 6.51 |  |
| Kraken | ashby | kraken.com | adapter-blocked | 46 | None | 7.34 | feed live with 46 jobs; repo board-field validator rejects '.' in slug |
| Kraken Tech | ashby | krakentech | validated | 70 | None | 6.38 |  |
| Lambda | ashby | lambda | validated | 106 | 95 | 7.09 |  |
| Langchain | ashby | langchain | validated | 103 | 103 | 8.91 |  |
| Ledger | ashby | ledger | validated | 19 | 13 | 7.89 |  |
| Legora | ashby | legora | validated | 323 | 341 | 6.34 |  |
| Leland | ashby | leland | validated | 192 | 191 | 4.95 |  |
| Lilt Production | ashby | lilt-production | validated | 463 | 452 | 4.92 |  |
| Linear | ashby | Linear | validated | 30 | 33 | 8.58 |  |
| Llamaindex | ashby | llamaindex | validated | 5 | 4 | 4.92 |  |
| M KOPA | ashby | M-KOPA | validated | 56 | 47 | 9.12 |  |
| Maintainx | ashby | maintainx | validated | 206 | 210 | 6.71 |  |
| Materialize | ashby | materialize | validated | 5 | 4 | 6.65 |  |
| Midjourney | ashby | midjourney | validated | 12 | 16 | 6.66 |  |
| Mistral.ai | ashby | mistral.ai | adapter-blocked | 287 | 252 | 7.9 | feed live with 287 jobs; repo board-field validator rejects '.' in slug |
| Modal | ashby | modal | validated | 54 | 43 | 5.41 |  |
| Mollie | ashby | Mollie | validated | 43 | 48 | 7.1 |  |
| Monday.com | ashby | monday.com | adapter-blocked | 131 | 125 | 7.77 | feed live with 131 jobs; repo board-field validator rejects '.' in slug |
| MotherDuck | ashby | MotherDuck | validated | 5 | 6 | 5.72 |  |
| N8n | ashby | n8n | validated | 87 | 55 | 8.83 |  |
| Neon | ashby | neon | validated | 1 | 1 | 7.08 |  |
| Neura Robotics Gmbh | ashby | neura-robotics-gmbh | validated | 418 | 429 | 4.32 |  |
| Notion | ashby | notion | validated | 178 | 165 | 8.56 |  |
| Openai | ashby | openai | validated | 886 | 840 | 10.12 |  |
| Oyster | ashby | oyster | validated | 13 | 21 | 6.69 |  |
| Pennylane | ashby | pennylane | validated | 209 | 202 | 7.85 |  |
| Perplexity | ashby | Perplexity | validated | 142 | 141 | 9.61 |  |
| Pinecone | ashby | pinecone | validated | 9 | 6 | 5.54 |  |
| Plaid | ashby | plaid | validated | 140 | 142 | 9.08 |  |
| Posthog | ashby | posthog | validated | 10 | 10 | 5.7 |  |
| Prefect | ashby | prefect | validated | 5 | 5 | 6.81 |  |
| Railway | ashby | railway | validated | 7 | 7 | 7.62 |  |
| Ramp | ashby | ramp | validated | 185 | 180 | 5.82 |  |
| Render | ashby | render | validated | 39 | 38 | 7.86 |  |
| Renuity | ashby | renuity | validated | 375 | 408 | 7.21 |  |
| Replicate | ashby | replicate | unvalidated | 0 | None | 6.6 | Ashby board not found: replicate |
| Resend | ashby | resend | validated | 8 | 14 | 7.07 |  |
| Rivianvw.tech | ashby | rivianvw.tech | adapter-blocked | 168 | 182 | 4.58 | feed live with 168 jobs; repo board-field validator rejects '.' in slug |
| Runpod | ashby | runpod | validated | 18 | 22 | 8.65 |  |
| Runway | ashby | Runway | validated | 3 | 3 | 7.28 |  |
| Sanity | ashby | sanity | validated | 34 | 31 | 7.61 |  |
| Saronic | ashby | saronic | validated | 324 | 274 | 3.58 |  |
| Secureframe | ashby | secureframe | validated | 9 | 8 | 6.24 |  |
| Sierra | ashby | Sierra | validated | 201 | 198 | 6.54 |  |
| Skydio | ashby | skydio | validated | 186 | 189 | 5.04 |  |
| Snowflake | ashby | snowflake | validated | 402 | 376 | 6.98 |  |
| Snyk | ashby | snyk | validated | 33 | 31 | 7.2 |  |
| Stability AI | ashby | stabilityai | unvalidated | 0 | None | 5.5 | Ashby board not found: stabilityai |
| Supabase | ashby | supabase | validated | 83 | 77 | 7.01 |  |
| Supercell | ashby | supercell | validated | 30 | 31 | 4.97 |  |
| Talkiatry | ashby | talkiatry | validated | 184 | 182 | 2.99 |  |
| Temporal | ashby | temporal | validated | 96 | 84 | 8.73 |  |
| Trainline | ashby | trainline | validated | 44 | 35 | 5.08 |  |
| Vanta | ashby | vanta | validated | 56 | 80 | 5.45 |  |
| Wayve | ashby | wayve | validated | 146 | 167 | 8.47 |  |
| Weaviate | ashby | weaviate | validated | 2 | 2 | 7.17 |  |
| Webflow | ashby | webflow | validated | 31 | None | 8.38 |  |
| Whoop | ashby | whoop | validated | 106 | 115 | 5.73 |  |
| Windsurf | ashby | windsurf | unvalidated | 0 | None | 6.15 | Ashby board not found: windsurf |
| Workos | ashby | workos | validated | 26 | 27 | 6.62 |  |
| Zapier | ashby | zapier | validated | 6 | 10 | 7.3 |  |
| Zed | ashby | zed | valid-empty | 0 | 2 | 5.96 |  |
| ASB Freight Co. | breezy | asb-freight-co | adapter-blocked | 150 | 150 | 5.9 | feed live with 150 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Alchemy Financial Group | breezy | alchemy-financial-group | adapter-blocked | 183 | 183 | 7.14 | feed live with 183 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| American Logistics Authority | breezy | american-logistics-authority | adapter-blocked | 2760 | 2760 | 9.77 | feed live with 2760 jobs; repo adapter crashes on real payloads (location/company are dicts, title i |
| Beacon Inspection | breezy | beacon-inspection | adapter-blocked | 121 | 121 | 5.89 | feed live with 121 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Bitdeer Technologies Group | breezy | bitdeer | adapter-blocked | 126 | 125 | 5.47 | feed live with 126 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Blue Sky Hospitality Solutions | breezy | blue-sky-hospitality-solutions | adapter-blocked | 175 | 181 | 5.88 | feed live with 175 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Busha | breezy | busha | adapter-blocked | 8 | 8 | 5.64 | feed live with 8 jobs; repo adapter crashes on real payloads (location/company are dicts, title is ` |
| CENSUS SA | breezy | census | adapter-blocked | 13 | 14 | 5.52 | feed live with 13 jobs; repo adapter crashes on real payloads (location/company are dicts, title is  |
| Caring Senior Service | breezy | caring | adapter-blocked | 251 | 255 | 6.21 | feed live with 251 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Chess Wizards | breezy | chess-wizards | adapter-blocked | 254 | 250 | 6.2 | feed live with 254 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Comprehensive Rehab Consultants | breezy | comprehensive-rehab-consultants | adapter-blocked | 211 | 206 | 4.96 | feed live with 211 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Dentsu Creative (MKTG) | breezy | mktg | adapter-blocked | 203 | 203 | 4.35 | feed live with 203 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| DrHouse, Inc. | breezy | drhouse-inc | adapter-blocked | 227 | 227 | 5.98 | feed live with 227 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Ensemble Performing Arts | breezy | ensemble-performing-arts | adapter-blocked | 169 | 171 | 5.02 | feed live with 169 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Everstar | breezy | everstar | adapter-blocked | 395 | 403 | 5.88 | feed live with 395 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Family Resource Home Care | breezy | family-resource-home-care | adapter-blocked | 295 | 295 | 6.1 | feed live with 295 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Gold Care Homes | breezy | gold-care-homes | adapter-blocked | 171 | 171 | 5.98 | feed live with 171 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Haystack | breezy | hstk | adapter-blocked | 1 | 1 | 4.36 | feed live with 1 jobs; repo adapter crashes on real payloads (location/company are dicts, title is ` |
| Home Genius Exteriors | breezy | home-genius-exteriors | adapter-blocked | 425 | 422 | 5.36 | feed live with 425 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| ISMIRA RECRUITMENT AGENCY | breezy | ismira | adapter-blocked | 393 | 393 | 8.36 | feed live with 393 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| KARE | breezy | kare | adapter-blocked | 436 | 436 | 7.69 | feed live with 436 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| KMG Prestige | breezy | kmg-prestige | adapter-blocked | 185 | 197 | 8.85 | feed live with 185 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Kimmel & Associates | breezy | kimmel-associates | adapter-blocked | 515 | 526 | 7.89 | feed live with 515 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| MTM LLC | breezy | mtm-llc | adapter-blocked | 88 | 117 | 7.11 | feed live with 88 jobs; repo adapter crashes on real payloads (location/company are dicts, title is  |
| Meron Financial Agency | breezy | meron-financial-agency | adapter-blocked | 250 | 250 | 6.94 | feed live with 250 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| National Assemblers | breezy | national-assemblers-inc | adapter-blocked | 236 | 238 | 8.02 | feed live with 236 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Prep Academy Tutors | breezy | prep-academy-tutors | adapter-blocked | 337 | 337 | 6.69 | feed live with 337 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Reiss | breezy | reiss | adapter-blocked | 224 | 237 | 6.81 | feed live with 224 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Rinvio | breezy | rinvio | adapter-blocked | 312 | 312 | 7.38 | feed live with 312 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| SRS Merchandising | breezy | srs-merchandising | adapter-blocked | 274 | 468 | 6.43 | feed live with 274 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Sage Haus | breezy | sage-haus | adapter-blocked | 313 | 313 | 4.6 | feed live with 313 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Salmonjobs | breezy | salmonjobs | adapter-blocked | 149 | 149 | 5.82 | feed live with 149 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Salt City Trucking | breezy | salt-city-trucking | adapter-blocked | 272 | 260 | 5.64 | feed live with 272 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Seek Now | breezy | seeknow | adapter-blocked | 130 | 130 | 4.21 | feed live with 130 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Small Potato Trucking | breezy | small-potato-trucking | adapter-blocked | 275 | 284 | 4.71 | feed live with 275 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Surge Staffing | breezy | surge | adapter-blocked | 244 | 228 | 4.04 | feed live with 244 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| TalentMovers | breezy | talentmovers | adapter-blocked | 131 | 130 | 4.22 | feed live with 131 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Terrestris Global Solutions | breezy | terrestris-global-solutions | adapter-blocked | 156 | 155 | 4.68 | feed live with 156 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| ThirdChannel | breezy | thirdchannel-inc | adapter-blocked | 796 | 773 | 5.19 | feed live with 796 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Trueline | breezy | trueline | adapter-blocked | 167 | 168 | 4.52 | feed live with 167 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Turner Mining Group | breezy | turner-mining-group | adapter-blocked | 204 | 200 | 5.62 | feed live with 204 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Vanguard-IP | breezy | vanguard-ip | adapter-blocked | 294 | 283 | 4.52 | feed live with 294 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
| Zifty | breezy | zifty | adapter-blocked | 127 | 128 | 4.76 | feed live with 127 jobs; repo adapter crashes on real payloads (location/company are dicts, title is |
|  ALO | greenhouse | aloyoga | validated | 668 | 763 | 9.25 |  |
| AB InBev  | Growth Group | greenhouse | abinbev | validated | 47 | 60 | 5.1 |  |
| ASM | greenhouse | asm | validated | 553 | 528 | 8.36 |  |
| Accenture Federal Services | greenhouse | accenturefederalservices | validated | 693 | 731 | 7.41 |  |
| Adyen | greenhouse | adyen | validated | 244 | 246 | 6.69 |  |
| Affirm | greenhouse | affirm | validated | 226 | 217 | 6.71 |  |
| Airbnb | greenhouse | airbnb | validated | 192 | 214 | 3.8 |  |
| Airtable | greenhouse | airtable | validated | 9 | 9 | 4.25 |  |
| Amwell | greenhouse | amwell | validated | 8 | 7 | 4.51 |  |
| Andela | greenhouse | andela | unvalidated | 0 | None | 18.41 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Anduril Industries | greenhouse | andurilindustries | validated | 2600 | 2598 | 12.2 |  |
| Anthropic | greenhouse | anthropic | validated | 665 | 668 | 11.18 |  |
| Aptos | greenhouse | aptoslabs | validated | 7 | 7 | 5.83 |  |
| Asana | greenhouse | asana | validated | 111 | 109 | 5.03 |  |
| Attentive | greenhouse | attentive | validated | 31 | 30 | 5.43 |  |
| Automattic | greenhouse | automattic | unvalidated | 0 | None | 18.41 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Axon | greenhouse | axon | validated | 477 | 502 | 8.96 |  |
| BAYADA Home Health Care | greenhouse | bayada | validated | 2570 | 2602 | 16.46 |  |
| BetterHelp | greenhouse | betterhelp | validated | 101 | 175 | 4.95 |  |
| BeyondTrust | greenhouse | beyondtrust | validated | 41 | 36 | 5.23 |  |
| Bird | greenhouse | bird | validated | 1 | 28 | 4.29 |  |
| Bitwarden | greenhouse | bitwarden | validated | 35 | 36 | 6.11 |  |
| Block | greenhouse | block | validated | 178 | 191 | 5.8 |  |
| BlueSky Telepsych | greenhouse | blueskytelepsych | validated | 467 | 456 | 8.33 |  |
| Bolt | greenhouse | bolt | unvalidated | 0 | None | 17.71 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Booking.com | greenhouse | bookingcom | unvalidated | 0 | None | 17.85 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Box | greenhouse | boxinc | validated | 144 | 149 | 6.73 |  |
| Braze | greenhouse | braze | validated | 389 | 345 | 6.47 |  |
| Brex | greenhouse | brex | validated | 258 | 286 | 7.1 |  |
| Buildkite | greenhouse | buildkite | validated | 16 | 8 | 7.46 |  |
| Calm.com | greenhouse | calm | validated | 1 | 1 | 4.96 |  |
| Capco | greenhouse | capco | validated | 698 | 697 | 7.11 |  |
| Carta | greenhouse | carta | validated | 81 | 78 | 4.3 |  |
| Carvana | greenhouse | carvana | validated | 1504 | 1660 | 8.26 |  |
| Centria Autism | greenhouse | centriaautism | validated | 949 | 832 | 9.66 |  |
| Chewy | greenhouse | chewy | unvalidated | 0 | None | 17.48 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Chime Financial, Inc | greenhouse | chime | validated | 77 | 71 | 5.96 |  |
| Chipper Cash | greenhouse | chippercash | unvalidated | 0 | None | 21.24 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| CircleCI | greenhouse | circleci | validated | 14 | 15 | 6.25 |  |
| Cloudflare | greenhouse | cloudflare | validated | 539 | 479 | 7.26 |  |
| Cockroach Labs | greenhouse | cockroachlabs | validated | 7 | 13 | 5.36 |  |
| Coinbase | greenhouse | coinbase | validated | 259 | 265 | 6.0 |  |
| Comet | greenhouse | comet | unvalidated | 0 | 1 | 21.93 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Confluent | greenhouse | confluent | unvalidated | 0 | None | 17.64 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Contentful | greenhouse | contentful | validated | 48 | 46 | 6.72 |  |
| Copper  | greenhouse | copperhome | validated | 2 | 2 | 6.0 |  |
| CoreWeave | greenhouse | coreweave | validated | 331 | 306 | 8.79 |  |
| Coupang | greenhouse | coupang | validated | 655 | 689 | 11.34 |  |
| Coursera | greenhouse | coursera | validated | 32 | 38 | 3.98 |  |
| Customer.io | greenhouse | customerio | validated | 20 | 26 | 4.92 |  |
| Dashlane | greenhouse | dashlane | validated | 16 | 16 | 5.78 |  |
| Databricks | greenhouse | databricks | validated | 844 | 895 | 9.9 |  |
| Datadog | greenhouse | datadog | validated | 390 | 384 | 6.73 |  |
| Deel | greenhouse | deel | unvalidated | 0 | None | 20.25 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Deno | greenhouse | deno | unvalidated | 0 | None | 21.64 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Discord | greenhouse | discord | validated | 32 | 26 | 3.39 |  |
| Doist | greenhouse | doist | unvalidated | 0 | None | 21.45 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| DoorDash | greenhouse | doordashusa | validated | 402 | None | 7.16 |  |
| Doximity | greenhouse | doximity | validated | 13 | 13 | 3.02 |  |
| Dropbox | greenhouse | dropbox | validated | 78 | 44 | 8.04 |  |
| Duolingo | greenhouse | duolingo | validated | 58 | 59 | 5.32 |  |
| Elastic | greenhouse | elastic | validated | 368 | 400 | 6.91 |  |
| Epic Games | greenhouse | epicgames | validated | 119 | 142 | 4.68 |  |
| EquipmentShare | greenhouse | equipmentsharecom | validated | 997 | 1077 | 10.89 |  |
| Esri | greenhouse | esri | validated | 455 | 486 | 7.8 |  |
| Etsy | greenhouse | etsy | unvalidated | 0 | None | 17.31 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Everlane | greenhouse | everlane | validated | 30 | 28 | 4.79 |  |
| Expedia Group | greenhouse | expediagroup | unvalidated | 0 | None | 13.28 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Eye Care Partners Career Opportunities | greenhouse | ecpcareers | validated | 448 | 468 | 8.47 |  |
| EōS Fitness | greenhouse | eosfitness | validated | 2906 | 2828 | 13.21 |  |
| Faire | greenhouse | faire | validated | 73 | 71 | 5.15 |  |
| Fastly | greenhouse | fastly | validated | 49 | 54 | 6.67 |  |
| FeverUp | greenhouse | feverup | validated | 591 | 566 | 10.79 |  |
| Figma | greenhouse | figma | validated | 132 | 139 | 5.1 |  |
| Fin | greenhouse | intercom | validated | 130 | 115 | 5.33 |  |
| Fireblocks | greenhouse | fireblocks | validated | 36 | 22 | 5.86 |  |
| Fiverr | greenhouse | fiverr | unvalidated | 0 | None | 19.6 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Fivetran  | greenhouse | fivetran | validated | 179 | 197 | 7.52 |  |
| Flatiron Health | greenhouse | flatironhealth | validated | 25 | 21 | 5.4 |  |
| Flutterwave | greenhouse | flutterwave | unvalidated | 0 | None | 18.9 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Front | greenhouse | front | unvalidated | 0 | None | 18.4 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Gemini | greenhouse | gemini | validated | 9 | 28 | 5.3 |  |
| General Assembly Remote Jobs  | greenhouse | remote | validated | 2 | 2 | 6.21 |  |
| GitLab | greenhouse | gitlab | validated | 230 | 254 | 5.9 |  |
| Glossier | greenhouse | glossier | validated | 14 | 21 | 5.1 |  |
| GoodRx | greenhouse | goodrx | unvalidated | 0 | None | 18.41 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Grafana Labs | greenhouse | grafanalabs | validated | 136 | 140 | 7.0 |  |
| Grubhub | greenhouse | grubhub | unvalidated | 0 | None | 18.4 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Gusto, Inc. | greenhouse | gusto | validated | 86 | 75 | 4.97 |  |
| Harness  | greenhouse | harnessinc | validated | 67 | 67 | 6.4 |  |
| HashiCorp | greenhouse | hashicorp | unvalidated | 0 | None | 17.75 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Headspace | greenhouse | hs | validated | 4 | 4 | 4.83 |  |
| Heap | greenhouse | heap | unvalidated | 0 | None | 17.8 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Hims & Hers | greenhouse | hims | unvalidated | 0 | None | 17.61 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| House Buyers of America | greenhouse | housebuyersofamerica | validated | 636 | 636 | 9.73 |  |
| HubSpot | greenhouse | hubspotjobs | validated | 63 | 147 | 5.01 |  |
| Instacart | greenhouse | instacart | validated | 104 | 85 | 4.53 |  |
| Khan Academy | greenhouse | khanacademy | validated | 6 | 3 | 3.87 |  |
| Klarna | greenhouse | klarna | unvalidated | 0 | None | 17.6 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Klaviyo | greenhouse | klaviyo | validated | 131 | 146 | 5.6 |  |
| Langan Engineering & Environmental Services | greenhouse | langanengineeringandenvironmentalservicesllc | validated | 567 | 586 | 9.42 |  |
| LastPass | greenhouse | lastpass | validated | 10 | 8 | 7.11 |  |
| LaunchDarkly | greenhouse | launchdarkly | validated | 35 | 38 | 6.14 |  |
| Lime | greenhouse | lime | unvalidated | 0 | None | 17.6 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Liquid Personnel | greenhouse | liquidpersonnel | validated | 1806 | 1774 | 28.66 |  |
| Loom | greenhouse | loom | unvalidated | 0 | None | 17.29 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Lucid Motors | greenhouse | lucidmotors | validated | 525 | 478 | 8.0 |  |
| Luno | greenhouse | luno | validated | 9 | 3 | 5.74 |  |
| Lyft | greenhouse | lyft | validated | 147 | 148 | 3.8 |  |
| M-KOPA | greenhouse | mkopa | unvalidated | 0 | None | 12.75 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Make | greenhouse | make | validated | 11 | 6 | 7.7 |  |
| MasterClass | greenhouse | masterclass | valid-empty | 0 | None | 4.92 | board resolves, no open roles |
| Mercury | greenhouse | mercury | validated | 67 | 79 | 5.16 |  |
| Meridial | greenhouse | agency | validated | 827 | 827 | 10.48 |  |
| MetaMask | greenhouse | consensys | validated | 10 | 12 | 5.45 |  |
| Michels Corporation | greenhouse | michelscorporation | validated | 590 | 608 | 10.05 |  |
| Mirakl | greenhouse | mirakl | validated | 23 | 21 | 4.8 |  |
| Miro | greenhouse | realtimeboardglobal | validated | 11 | 12 | 3.3 |  |
| Mixpanel | greenhouse | mixpanel | validated | 35 | 41 | 6.3 |  |
| Modern Health | greenhouse | modernhealth | validated | 6 | 3 | 5.31 |  |
| MongoDB | greenhouse | mongodb | validated | 434 | 390 | 8.4 |  |
| Moniepoint | greenhouse | moniepoint | validated | 69 | 69 | 4.22 |  |
| Monzo | greenhouse | monzo | validated | 66 | 57 | 6.41 |  |
| N26 | greenhouse | n26 | validated | 23 | 34 | 6.89 |  |
| Navan | greenhouse | tripactions | validated | 233 | 234 | 4.77 |  |
| Netflix | greenhouse | netflix | unvalidated | 0 | None | 15.06 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Netlify | greenhouse | netlify | validated | 5 | 5 | 7.0 |  |
| New York Times | greenhouse | nyt | unvalidated | 0 | None | 11.85 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Niantic | greenhouse | niantic | unvalidated | 0 | None | 14.69 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| OKX | greenhouse | okx | validated | 403 | 391 | 6.1 |  |
| OOS Management Corp. | greenhouse | oosmanagementcorp | validated | 2307 | 1498 | 10.56 |  |
| Okta | greenhouse | okta | validated | 356 | 362 | 6.57 |  |
| One Medical | greenhouse | onemedical | validated | 325 | 343 | 5.9 |  |
| Oscar Health | greenhouse | oscar | validated | 181 | 183 | 3.95 |  |
| Otter.ai | greenhouse | otterai | validated | 14 | 18 | 4.65 |  |
| Ouihelp | greenhouse | ouihelp | validated | 692 | 695 | 8.49 |  |
| Ozow | greenhouse | ozow | unvalidated | 0 | 10 | 14.39 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| PLS | greenhouse | plscareers | validated | 782 | 781 | 7.27 |  |
| PRISMA | greenhouse | prisma6 | validated | 3 | 3 | 6.33 |  |
| PagerDuty | greenhouse | pagerduty | validated | 51 | 46 | 5.62 |  |
| Paystack | greenhouse | paystack | unvalidated | 0 | None | 14.39 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Peloton | greenhouse | peloton | validated | 46 | 40 | 4.94 |  |
| Pinterest | greenhouse | pinterest | validated | 145 | 163 | 4.0 |  |
| PlanetScale | greenhouse | planetscale | validated | 6 | 12 | 6.17 |  |
| Private Equity Insights | greenhouse | privateequityinsights | validated | 1152 | 1284 | 7.21 |  |
| Prolific Academic Ltd | greenhouse | prolificacademicltd | validated | 4275 | 4174 | 14.03 |  |
| Pulse Healthcare | greenhouse | pulse | validated | 2808 | 2805 | 30.53 |  |
| Pulumi  | greenhouse | pulumicorporation | validated | 3 | 4 | 5.3 |  |
| RAMP | greenhouse | ramp | validated | 1 | 1 | 5.2 |  |
| Reddit | greenhouse | reddit | validated | 171 | 145 | 3.9 |  |
| Retool | greenhouse | retool | unvalidated | 0 | None | 12.71 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Revolut | greenhouse | revolut | unvalidated | 0 | None | 12.21 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Riot Games | greenhouse | riotgames | validated | 191 | None | 6.22 |  |
| Roblox | greenhouse | roblox | validated | 259 | 271 | 6.02 |  |
| Rocket Lab Corporation | greenhouse | rocketlab | validated | 544 | 543 | 8.47 |  |
| SQUAD | greenhouse | squad | validated | 9 | 9 | 4.8 |  |
| SafetyWing | greenhouse | safetywing | unvalidated | 0 | None | 13.71 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Salesloft | greenhouse | salesloft | validated | 18 | 23 | 6.53 |  |
| Samsara | greenhouse | samsara | validated | 299 | 319 | 6.6 |  |
| Shopify | greenhouse | shopify | unvalidated | 0 | None | 13.5 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Skyscanner | greenhouse | skyscanner | unvalidated | 0 | None | 13.38 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Smartsheet | greenhouse | smartsheet | validated | 85 | 73 | 5.44 |  |
| Snap | greenhouse | snap | unvalidated | 0 | None | 13.04 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| SoFi | greenhouse | sofi | validated | 58 | 48 | 7.51 |  |
| Sonos | greenhouse | sonos | unvalidated | 0 | None | 11.9 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| SoundCloud | greenhouse | soundcloud71 | validated | 13 | 14 | 3.81 |  |
| Sourcegraph | greenhouse | sourcegraph91 | validated | 9 | 6 | 8.34 |  |
| SpaceX | greenhouse | spacex | validated | 3349 | 2758 | 16.31 |  |
| Speechify | greenhouse | speechify | validated | 738 | 738 | 8.91 |  |
| Storyblok | greenhouse | storyblok | validated | 9 | 11 | 5.84 |  |
| Stripe | greenhouse | stripe | validated | 753 | 785 | 6.84 |  |
| Svetness Personal Training | greenhouse | svetness | validated | 5065 | 5039 | 16.51 |  |
| Tailscale | greenhouse | tailscale | validated | 90 | 79 | 5.31 |  |
| Talkspace | greenhouse | talkspace | validated | 17 | 20 | 4.5 |  |
| Tempus | greenhouse | tempus | unvalidated | 0 | None | 11.16 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Toast | greenhouse | toast | validated | 290 | 355 | 3.42 |  |
| Together AI | greenhouse | togetherai | validated | 82 | 80 | 5.63 |  |
| Toptal | greenhouse | toptal | unvalidated | 0 | None | 16.94 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| TravelPerk | greenhouse | travelperk | unvalidated | 0 | None | 15.01 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Tripadvisor | greenhouse | tripadvisor | validated | 21 | 14 | 4.77 |  |
| Twilio | greenhouse | twilio | validated | 102 | 114 | 4.77 |  |
| Twitch | greenhouse | twitch | validated | 53 | 58 | 4.89 |  |
| Two Chairs | greenhouse | twochairs | validated | 44 | 39 | 5.93 |  |
| Uber | greenhouse | uber | unvalidated | 0 | None | 14.7 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Udacity | greenhouse | udacity | validated | 13 | 23 | 3.34 |  |
| Udemy | greenhouse | udemy | unvalidated | 0 | 2 | 14.8 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Unity | greenhouse | unity | unvalidated | 0 | None | 14.79 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Upstream Rehabilitation | greenhouse | urpt | validated | 1154 | 1184 | 11.4 |  |
| Upwork | greenhouse | upwork | validated | 4 | 4 | 3.9 |  |
| Vercel | greenhouse | vercel | validated | 81 | 86 | 7.18 |  |
| Veterinary Emergency Group (VEG) | greenhouse | veterinaryemergencygroupst | validated | 1234 | 1181 | 7.01 |  |
| WPP Media | greenhouse | wppmedia | validated | 762 | 812 | 7.51 |  |
| Warp | greenhouse | warp | validated | 5 | 5 | 5.93 |  |
| Wayfair | greenhouse | wayfair | unvalidated | 0 | None | 10.78 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Western Veterinary Partners | greenhouse | westernveterinarypartnersllc | validated | 482 | 491 | 8.02 |  |
| Wise Worksite Field Sales  | greenhouse | wise | validated | 19 | 19 | 5.32 |  |
| Wrike | greenhouse | wrike | validated | 64 | 66 | 5.09 |  |
| XPENG | greenhouse | xpengmotors | validated | 21 | 20 | 4.62 |  |
| Yelp | greenhouse | yelp | unvalidated | 0 | None | 12.82 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Zendesk | greenhouse | zendesk | unvalidated | 0 | None | 12.83 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| ZipRecruiter | greenhouse | ziprecruiter | validated | 49 | 57 | 3.88 |  |
| Zocdoc | greenhouse | zocdoc | validated | 63 | 67 | 4.08 |  |
| Zscaler | greenhouse | zscaler | validated | 366 | 373 | 7.66 |  |
| Zynga  | greenhouse | zyngacareers | validated | 40 | 44 | 4.16 |  |
| dbt Labs | greenhouse | dbt | unvalidated | 0 | None | 12.65 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| edX | greenhouse | edx | unvalidated | 0 | None | 12.49 | 404 on US host; EU host unreachable from this environment (FetchError) — an EU-hosted board could no |
| Allbirds | lever | allbirds | unvalidated | 0 | None | 8.79 | 404 fetching https://api.eu.lever.co/v0/postings/allbirds?mode=json&limit=1 |
| Amtengineering | lever | amtengineering | validated | 1 | 109 | 4.69 |  |
| Andersencorp | lever | andersencorp | validated | 1 | 109 | 5.51 |  |
| Aogarciaagency | lever | aogarciaagency | validated | 1 | 3156 | 6.52 |  |
| Aprio | lever | Aprio | validated | 1 | 199 | 11.03 |  |
| Auth0 | lever | auth0 | unvalidated | 0 | None | 10.09 | 404 fetching https://api.eu.lever.co/v0/postings/auth0?mode=json&limit=1 |
| Bluelightconsulting | lever | bluelightconsulting | validated | 1 | 653 | 6.55 |  |
| Boxlunch | lever | boxlunch | validated | 1 | 4662 | 26.97 |  |
| Brillio 2 | lever | brillio-2 | validated | 1 | 219 | 3.65 |  |
| CesiumAstro | lever | CesiumAstro | validated | 1 | 358 | 4.09 |  |
| Cfsenergy | lever | cfsenergy | validated | 1 | 143 | 1.64 |  |
| Ciandt | lever | ciandt | validated | 1 | 114 | 5.58 |  |
| Cirrus | lever | cirrus | validated | 1 | 126 | 4.76 |  |
| Csmcy | lever | csmcy | validated | 1 | 208 | 5.49 |  |
| Despegar | lever | despegar | validated | 1 | 121 | 2.66 |  |
| Filevine | lever | filevine | validated | 1 | 115 | 2.76 |  |
| Getwingapp | lever | getwingapp | validated | 1 | 390 | 3.9 |  |
| Ghj | lever | ghj | validated | 1 | 120 | 4.89 |  |
| Glassdoor | lever | glassdoor | unvalidated | 0 | None | 8.74 | 404 fetching https://api.eu.lever.co/v0/postings/glassdoor?mode=json&limit=1 |
| Gopuff | lever | gopuff | validated | 1 | 777 | 5.98 |  |
| Ivcevidensia | lever | ivcevidensia | validated | 1 | 583 | 8.86 |  |
| Jobgether | lever | jobgether | validated | 1 | 4009 | 5.87 |  |
| King | lever | king | unvalidated | 0 | None | 8.58 | 404 fetching https://api.eu.lever.co/v0/postings/king?mode=json&limit=1 |
| Lessen | lever | lessen | validated | 1 | 117 | 8.26 |  |
| Lyrahealth | lever | lyrahealth | validated | 1 | 487 | 4.45 |  |
| Menta | lever | menta | validated | 1 | 214 | 3.12 |  |
| Mobileye | lever | mobileye | validated | 1 | 176 | 17.08 |  |
| Murgadoautomotive | lever | murgadoautomotive | validated | 1 | 145 | 2.45 |  |
| Ninjavan | lever | ninjavan | validated | 1 | 144 | 1.36 |  |
| Outreach | lever | outreach | validated | 1 | 15 | 5.29 |  |
| Palantir | lever | palantir | validated | 1 | 302 | 3.35 |  |
| Paytm | lever | paytm | validated | 1 | 202 | 2.82 |  |
| Pigment | lever | pigment | validated | 1 | 126 | 3.03 |  |
| Quantinuum | lever | quantinuum | validated | 1 | 124 | 7.24 |  |
| Ro | lever | ro | validated | 1 | 56 | 3.47 |  |
| Roshalimaging | lever | roshalimaging | validated | 1 | 116 | 3.58 |  |
| Rws | lever | rws | validated | 1 | 132 | 3.21 |  |
| Seb | lever | seb | validated | 1 | 131 | 4.84 |  |
| Sonarsource | lever | sonarsource | validated | 1 | 109 | 3.78 |  |
| Spotify | lever | spotify | validated | 1 | 87 | 5.3 |  |
| Sunsrce | lever | sunsrce | validated | 1 | 257 | 3.58 |  |
| Veeva | lever | veeva | validated | 1 | 861 | 12.75 |  |
| Warby Parker | lever | warbyparker | unvalidated | 0 | None | 12.23 | 404 fetching https://api.eu.lever.co/v0/postings/warbyparker?mode=json&limit=1 |
| Weloglobal | lever | weloglobal | validated | 1 | 444 | 28.5 |  |
| Woven By Toyota | lever | woven-by-toyota | validated | 1 | 136 | 2.09 |  |
| Xsolla | lever | xsolla | validated | 1 | 186 | 2.16 |  |
| Yassir | lever | Yassir | validated | 1 | 120 | 2.96 |  |
| Zoox | lever | zoox | validated | 1 | 241 | 22.65 |  |
| (MD231 Korbach) C.C. Curtze GmbH & Co. KG | personio | bauenundleben | validated | 133 | 130 | 9.01 |  |
| 1KOMMA5° Technology GmbH | personio | 1komma5grad | validated | 353 | 352 | 7.18 |  |
| 23 Avantgarde Management GmbH | personio | avantgarde | validated | 92 | 96 | 8.25 |  |
| Augenklinik Universitätsallee Bremen GmbH | personio | bergmanclinics | validated | 62 | 61 | 5.6 |  |
| Autohaus Bleker GmbH | personio | autohaus-bleker-gmbh | validated | 65 | 65 | 5.47 |  |
| Automobile Tiemeyer GmbH | personio | tiemeyer | validated | 125 | 125 | 7.69 |  |
| BAUER Schaltanlagen GmbH & Co. KG | personio | bauer-elektroanlagen | validated | 175 | 172 | 7.19 |  |
| Basecamp | personio | basecamp | validated | 3 | 3 | 6.57 |  |
| Brillen Rottler GmbH & Co. KG | personio | rottler | validated | 206 | 205 | 5.78 |  |
| CDS Betriebs GmbH Lübeck | personio | cafedelsol | validated | 114 | 115 | 4.18 |  |
| Convalere AG | personio | convalereag | validated | 100 | 105 | 6.09 |  |
| FLOW media Berlin GmbH | personio | flow | validated | 2 | 3 | 5.88 |  |
| FLZR GmbH | personio | 1sp-agency | validated | 169 | 179 | 7.21 |  |
| Fischbach Wohnungssanierung GmbH | personio | fischbach-gruppe | validated | 93 | 91 | 6.63 |  |
| Friedrich Zufall GmbH & Co. KG | personio | friedrich-zufall-gmbh | validated | 81 | 84 | 6.34 |  |
| Gambit | personio | gambit | validated | 89 | 88 | 5.76 |  |
| GeldernMED Therapiezentrum GmbH | personio | apelos | validated | 168 | 168 | 6.51 |  |
| HWP Substanzbau GmbH | personio | hwp | validated | 118 | 120 | 7.51 |  |
| Herbrand Verwaltung & Dienstleistung GmbH | personio | herbrand-gruppe | validated | 80 | 80 | 6.26 |  |
| HomeServe Deutschland Holding GmbH & Co. KG | personio | homeserve | validated | 165 | 164 | 6.79 |  |
| Ingenieurbüro Koppe GmbH | personio | konzmann-gmbh | validated | 139 | 133 | 7.5 |  |
| KB Augsburg GmbH | personio | kb1 | validated | 106 | 106 | 6.21 |  |
| Kitarino NRW gGmbH | personio | kitarino-service-gmbh | validated | 65 | 66 | 6.96 |  |
| Lindenhaeghe B.V. | personio | certify360 | validated | 61 | 61 | 6.72 |  |
| MVZ Zahnzentrum Kudamm GmbH | personio | dental21 | validated | 178 | 167 | 6.28 |  |
| OUNDA GmbH | personio | ounda-gmbh | validated | 60 | 63 | 5.76 |  |
| Omio | personio | omio | unvalidated | 0 | None | 5.14 | 404 fetching https://omio.jobs.personio.de/xml?language=en |
| Riedel Bau AG | personio | riedel-bau-ag | validated | 82 | 82 | 7.82 |  |
| SUNGROW POLSKA SPÓŁKA Z OGRANICZONĄ ODPOWIEDZIALNOŚCIĄ | personio | sungrow-emea | validated | 153 | 150 | 6.41 |  |
| Skalbach Gmbh | personio | skalbach-gmbh | validated | 182 | 246 | 6.61 |  |
| Subcompany1 | personio | demorecruiting | validated | 155 | 155 | 6.28 |  |
| TMS Trademarketing Service GmbH | personio | tmsgmbh | validated | 198 | 203 | 6.41 |  |
| TSA Public Service GmbH | personio | teleport | validated | 5 | 5 | 5.51 |  |
| Teupe & Söhne Gerüstbau GmbH | personio | teupe | validated | 123 | 124 | 8.61 |  |
| University of Europe for Applied Sciences GmbH | personio | gus-germany | validated | 81 | 80 | 9.33 |  |
| Vössing Ingenieurgesellschaft mbH | personio | voessing | validated | 89 | 88 | 5.49 |  |
| Weber-Ingenieure GmbH | personio | weber-ingenieure-gmbh | validated | 67 | 68 | 7.21 |  |
| Wolfgang Denzel Auto AG | personio | denzel-gruppe | validated | 82 | 82 | 7.58 |  |
| Workidentity | personio | workidentity | validated | 88 | 87 | 7.9 |  |
| Zollsoft | personio | zollsoft | validated | 66 | 67 | 5.65 |  |
| ]init[ AG | personio | init-ag | validated | 250 | 239 | 6.39 |  |
| pmX GmbH | personio | pmx | validated | 126 | 124 | 8.59 |  |
| rund ums grün AG | personio | garla | validated | 116 | 116 | 7.3 |  |
| zahneins GmbH | personio | zahneinsgmbh | validated | 168 | 171 | 6.71 |  |
| Arc | recruitee | vacancies | adapter-blocked | 5 | 2 | 6.89 | feed live with 5 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Arsipa GmbH | recruitee | arsipa | adapter-blocked | 138 | 117 | 8.78 | feed live with 138 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Avedo - Eine Marke der Ströer X GmbH | recruitee | avedo | adapter-blocked | 148 | 178 | 7.58 | feed live with 148 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Baker Tilly (Netherlands) B.V. | recruitee | bakertilly | adapter-blocked | 132 | 142 | 7.92 | feed live with 132 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Ballast Nedam | recruitee | ballastnedam | adapter-blocked | 144 | 142 | 9.59 | feed live with 144 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Bikeshift | recruitee | bikeshift | adapter-blocked | 136 | 134 | 7.41 | feed live with 136 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Boulangerie Ange | recruitee | boulangerieange | adapter-blocked | 268 | 287 | 6.19 | feed live with 268 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Careyn | recruitee | careyn | adapter-blocked | 318 | 320 | 4.29 | feed live with 318 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Clay Hospitality | recruitee | clay | adapter-blocked | 13 | 15 | 6.68 | feed live with 13 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Conclusion Services B.V. | recruitee | conclusion | adapter-blocked | 134 | 139 | 10.97 | feed live with 134 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Die Grenze BV | recruitee | diegrenze | adapter-blocked | 155 | 156 | 9.1 | feed live with 155 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Dura Vermeer | recruitee | duravermeer | adapter-blocked | 383 | 374 | 5.79 | feed live with 383 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| EWOR GmbH | recruitee | eworgmbh | adapter-blocked | 500 | 243 | 8.86 | feed live with 500 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Florence | recruitee | florence | adapter-blocked | 171 | 169 | 8.42 | feed live with 171 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| GGZ Rivierduinen | recruitee | rivierduinen | adapter-blocked | 183 | 188 | 12.73 | feed live with 183 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| GGz Breburg | recruitee | ggzbreburg | adapter-blocked | 130 | 123 | 9.66 | feed live with 130 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| GGz Centraal | recruitee | ggzcentraal | adapter-blocked | 286 | 276 | 10.44 | feed live with 286 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Huawei Technologies Canada Co., Ltd. | recruitee | huaweicanada | adapter-blocked | 189 | 186 | 9.45 | feed live with 189 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Hudson Manpower | recruitee | hudsonmanpower | adapter-blocked | 194 | 195 | 8.44 | feed live with 194 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Kenniscentrum Sociaal Domein | recruitee | kenniscentrumsociaaldomein | adapter-blocked | 192 | 172 | 8.98 | feed live with 192 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Koninklijke Sportfondsen Nederland B.V. | recruitee | koninklijkesportfondsennederlandbv | adapter-blocked | 152 | 165 | 9.01 | feed live with 152 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Kruger NearShore LLC - Rekluti | recruitee | easyapplyrekluti | adapter-blocked | 247 | 242 | 7.04 | feed live with 247 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Kruger NearShore LLC - Rekluti | recruitee | easyapplyrimutee | adapter-blocked | 247 | 242 | 15.41 | feed live with 247 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| L'Univers NOZ | recruitee | nozrecrute | adapter-blocked | 152 | 129 | 8.03 | feed live with 152 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Nord-Ostsee Automobile | recruitee | nordostseeautomobile | adapter-blocked | 127 | 128 | 10.93 | feed live with 127 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| PHW-Gruppe | recruitee | phw | adapter-blocked | 214 | 214 | 8.12 | feed live with 214 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| PIA Group Nederland | recruitee | piagroupnetherlands | adapter-blocked | 135 | 139 | 10.15 | feed live with 135 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| RTL | recruitee | rtl | adapter-blocked | 4 | 5 | 7.93 | feed live with 4 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Ritter von Gral GmbH | recruitee | rittervongralgmbh | adapter-blocked | 125 | 125 | 6.97 | feed live with 125 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Stichting Kwintes | recruitee | stichtingkwintes | adapter-blocked | 107 | 127 | 8.0 | feed live with 107 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Tab med GmbH | recruitee | tabmed | adapter-blocked | 293 | 293 | 6.67 | feed live with 293 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| TechBiz Global GmbH | recruitee | techbizglobal | adapter-blocked | 227 | 217 | 8.84 | feed live with 227 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Tether Operations Limited | recruitee | tether | adapter-blocked | 188 | 234 | 6.78 | feed live with 188 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Thuisgenoten | recruitee | werkenbijthuisgenoten | adapter-blocked | 132 | 128 | 9.31 | feed live with 132 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| TransPerfect | recruitee | tgs | adapter-blocked | 809 | 715 | 15.73 | feed live with 809 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| TransPerfect | recruitee | transperfect | adapter-blocked | 809 | 715 | 13.23 | feed live with 809 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| TransPerfect | recruitee | transperfect4 | adapter-blocked | 809 | 715 | 14.93 | feed live with 809 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| VDK Groep B.V. | recruitee | vdkgroep | adapter-blocked | 719 | 704 | 10.2 | feed live with 719 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| Vebego Facility Services Germany | recruitee | vebegofacilityservices3 | adapter-blocked | 89 | 120 | 8.47 | feed live with 89 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| VluchtelingenWerk | Vrijwilligers | recruitee | vluchtelingenwerkvrijwilligers | adapter-blocked | 292 | 287 | 7.18 | feed live with 292 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| aaff B.V. | recruitee | aaff | adapter-blocked | 333 | 349 | 5.89 | feed live with 333 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| bunq | recruitee | bunq | adapter-blocked | 16 | 23 | 6.3 | feed live with 16 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| cbs Corporate Business Solutions GmbH | recruitee | cbsconsulting | adapter-blocked | 201 | 185 | 11.43 | feed live with 201 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| deCircle | recruitee | decircletalentpartner | adapter-blocked | 252 | 252 | 8.25 | feed live with 252 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| zara | recruitee | zara | adapter-blocked | 8 | 8 | 8.58 | feed live with 8 offers; repo adapter crashes on bool `remote` (normalise_work_mode .strip()) |
| AECOM | smartrecruiters | AECOM2 | validated | 1 | 5498 | 10.02 |  |
| ALTEN | smartrecruiters | ALTEN | validated | 1 | 1192 | 12.34 |  |
| ASOS | smartrecruiters | ASOS | validated | 1 | 67 | 13.69 |  |
| AbbVie | smartrecruiters | AbbVie | validated | 1 | 2059 | 10.33 |  |
| AccorHotel | smartrecruiters | AccorHotel | validated | 1 | 6180 | 8.59 |  |
| Alphabe Insight Inc | smartrecruiters | AlphabeInsightInc | validated | 1 | 1654 | 11.5 |  |
| Artech Information System LLC | smartrecruiters | artechinformationsystemllc | validated | 1 | 1325 | 12.77 |  |
| Bosch Group | smartrecruiters | BoschGroup | validated | 1 | 5085 | 10.89 |  |
| Canva | smartrecruiters | Canva | validated | 1 | 33 | 12.34 |  |
| City and County Healthcare Group Ltd | smartrecruiters | CityCountyHealthcareGroupLtd | validated | 1 | 1327 | 14.14 |  |
| City of New York | smartrecruiters | CityOfNewYork | validated | 1 | 1713 | 10.56 |  |
| Collabera | smartrecruiters | Collabera2 | validated | 1 | 1663 | 10.99 |  |
| Deloitte | smartrecruiters | Deloitte6 | validated | 1 | 280 | 12.16 |  |
| Domino's | smartrecruiters | Dominos | validated | 1 | 25013 | 10.28 |  |
| Drees & Sommer SE | smartrecruiters | DreesSommerSE | validated | 1 | 1377 | 12.58 |  |
| Egis Group | smartrecruiters | EgisGroup | validated | 1 | 1638 | 11.68 |  |
| Endeavor IT Solution | smartrecruiters | EndeavorITSolution | validated | 1 | 8449 | 10.44 |  |
| Eurofins | smartrecruiters | Eurofins | validated | 1 | 2582 | 8.88 |  |
| Express Oil Change & Tire Engineers | smartrecruiters | EOCTEBP | validated | 1 | 1254 | 11.78 |  |
| Freshworks | smartrecruiters | Freshworks | validated | 1 | 120 | 14.63 |  |
| GONG! | smartrecruiters | gong | validated | 1 | 7 | 12.53 |  |
| Greene King | smartrecruiters | GreeneKing | validated | 1 | 4116 | 7.9 |  |
| Groupement Mousquetaires | smartrecruiters | GroupementMousquetaires | validated | 1 | 9148 | 10.39 |  |
| H&M Group | smartrecruiters | HMGroup | validated | 1 | 2005 | 12.37 |  |
| Henry Ford Health | smartrecruiters | HenryFordHealth1 | validated | 1 | 1500 | 13.32 |  |
| Home Instead | smartrecruiters | HomeInsteadCare | validated | 1 | 2661 | 9.92 |  |
| Inetum | smartrecruiters | Inetum2 | validated | 1 | 1732 | 10.39 |  |
| JYSK | smartrecruiters | JYSK | validated | 1 | 2984 | 11.29 |  |
| Jobs for Humanity | smartrecruiters | JobsForHumanity | validated | 1 | 3053 | 10.38 |  |
| METRO/MAKRO | smartrecruiters | METROMAKRO | validated | 1 | 1570 | 12.62 |  |
| NBCUniversal | smartrecruiters | NBCUniversal3 | validated | 1 | 531 | 14.87 |  |
| Northwestern Memorial Healthcare | smartrecruiters | NorthwesternMedicine | validated | 1 | 1387 | 13.14 |  |
| Pilot Company | smartrecruiters | PilotCompany | validated | 1 | 1898 | 10.65 |  |
| Primark | smartrecruiters | Primark | validated | 1 | 763 | 12.89 |  |
| ProSidian Consulting, LLC | smartrecruiters | prosidianconsulting | validated | 1 | 4084 | 9.61 |  |
| R+V Allgemeine Versicherung AG | smartrecruiters | RVAllgemeineVersicherungenAG | validated | 1 | 1277 | 12.33 |  |
| Red Bull | smartrecruiters | RedBull | validated | 1 | 1237 | 11.69 |  |
| SAP IT Business Systeme | smartrecruiters | SAPITBusinessSysteme | validated | 1 | 1257 | 15.36 |  |
| SGS | smartrecruiters | SGS | validated | 1 | 4587 | 10.18 |  |
| SQUIRCLE IT CONSULTING SERVICES PVT. LTD | smartrecruiters | SQUIRCLEITCONSULTINGSERVICESPVTLTD | validated | 1 | 1770 | 12.31 |  |
| Securitas | smartrecruiters | Securitas | validated | 1 | 1320 | 13.87 |  |
| ServiceNow | smartrecruiters | ServiceNow | empty-unvalidated | 0 | 817 | 7.64 | 200 + empty list; unknown companies look identical |
| Sonsoft Inc | smartrecruiters | SonsoftInc | validated | 1 | 6509 | 10.13 |  |
| Sopra Steria | smartrecruiters | SopraSteria1 | validated | 1 | 2100 | 10.12 |  |
| Turner & Townsend | smartrecruiters | TurnerTownsend | validated | 1 | 3570 | 9.59 |  |
| USM | smartrecruiters | USM2 | validated | 1 | 1483 | 12.44 |  |
| Veolia Environnement SA | smartrecruiters | VeoliaEnvironnementSA | validated | 1 | 2694 | 9.75 |  |
| Weblee Technologies | smartrecruiters | WebleeTechnologies | validated | 1 | 3861 | 9.62 |  |
| Amartha | workable | amartha | validated | 541 | 620 | 6.42 |  |
| ApexFocusGroup | workable | afg | validated | 1466 | 1466 | 7.01 |  |
| Apt Resources | workable | apt-resources | validated | 636 | 603 | 7.05 |  |
| CXG | workable | cxg | validated | 1594 | 1553 | 8.39 |  |
| Capgemini | workable | capgemini-insurance | validated | 444 | 384 | 8.72 |  |
| City Wide Facility Solutions | workable | citywide | validated | 508 | 528 | 9.87 |  |
| Clients Blackbox, Inc. | workable | clients-blackbox-inc | validated | 2474 | 2079 | 10.55 |  |
| Cognizant | workable | devbridge | validated | 2 | 2 | 4.64 |  |
| Commonwealth Medical Services | workable | commonwealth-medical-services | validated | 1258 | 1267 | 8.31 |  |
| Cross Border Talents | workable | crossbordertalents | validated | 662 | 631 | 6.53 |  |
| Elevate | workable | elevate-7 | validated | 547 | 544 | 9.01 |  |
| Eram Talent | workable | eramtalent-1 | validated | 1397 | 1367 | 6.99 |  |
| Feeld | workable | feeldco | validated | 6 | 9 | 7.44 |  |
| Fuku | workable | fuku | validated | 879 | 797 | 6.96 |  |
| Geeks on Site | workable | geeks-on-site | validated | 631 | 610 | 4.6 |  |
| GetYourGuide | workable | getyourguide | valid-empty | 0 | None | 4.89 |  |
| Gotham Enterprises Ltd | workable | gotham-enterprises | validated | 923 | 958 | 5.81 |  |
| Greenlife Healthcare Staffing | workable | greenlife-healthcare-staffing-1 | validated | 973 | 968 | 5.98 |  |
| Hire Overseas | workable | hire-overseas | validated | 712 | 713 | 8.27 |  |
| Hire Resolve.com | workable | hire-resolve-the-top-recruitment-agency | validated | 1651 | 1724 | 6.81 |  |
| Hotjar | workable | hotjar | valid-empty | 0 | None | 4.81 |  |
| Hugging Face | workable | huggingface | validated | 9 | 6 | 5.96 |  |
| Huzzle | workable | huzzle | validated | 2077 | 2169 | 8.28 |  |
| ICBD | workable | icbd-holdings | validated | 527 | 520 | 12.29 |  |
| Kia Veterans Technician Apprenticeship Program (VTAP) | workable | kiavets | valid-empty | 0 | 558 | 5.68 |  |
| Kreyco | workable | kreyco | validated | 4652 | 4640 | 12.86 |  |
| Kuda Technologies Ltd | workable | kuda | validated | 5 | 11 | 7.54 |  |
| LV Petroleum | workable | lv-petroleum | validated | 545 | 525 | 10.92 |  |
| Mediix | workable | mediix-recruitment | validated | 514 | 555 | 9.38 |  |
| Mercier Consultancy | workable | mercier-consultancy | valid-empty | 0 | 1272 | 4.5 |  |
| Mercier Consultancy Group | workable | mercier-consultancy-group | validated | 2785 | 2314 | 11.39 |  |
| Mindrift | workable | toloka-ai | validated | 4159 | 2394 | 15.1 |  |
| Müller`s Solutions | workable | mullers-solutions-1 | validated | 911 | 892 | 6.67 |  |
| Next Job Abroad | workable | next-job-abroad | validated | 4132 | 3907 | 17.27 |  |
| NoGigiddy | workable | nogigiddy | validated | 1822 | 1822 | 7.19 |  |
| PARS Therapy | workable | pars-therapy | validated | 495 | 515 | 8.7 |  |
| Pavago | workable | pavago | validated | 2618 | 2601 | 16.22 |  |
| Raydar | workable | raydar | validated | 941 | 982 | 6.19 |  |
| Rentokil Initial | workable | rentokil-initial | validated | 638 | 633 | 6.61 |  |
| Skillshare | workable | skillshare | validated | 3 | 3 | 5.66 |  |
| Solution SFT | workable | solution-sft | validated | 1171 | 1168 | 8.03 |  |
| Super Soccer Stars | workable | super-soccer-stars | validated | 904 | 910 | 6.07 |  |
| TEHORA | workable | tehora | validated | 1632 | 1591 | 9.34 |  |
| Talent Trader Group | workable | talent-trader-group | validated | 862 | 861 | 4.16 |  |
| Two95 International Inc. | workable | two95-international-inc-3 | validated | 884 | 808 | 7.1 |  |
| Uptalent.io | workable | uptalent-dot-i-o | validated | 1050 | 1044 | 7.75 |  |
| Valneva | workable | valneva | validated | 10 | 10 | 6.35 |  |
| WealthBridge Financial Group | workable | wealthbridge-financial-group | validated | 1299 | 1298 | 6.85 |  |
| Weekday AI | workable | weekday-1 | validated | 1194 | 905 | 8.25 |  |
| AIMCo | workday | aimco/AIMCoCareers | validated | 4 | None | 8.96 |  |
| Accenture | workday | accenture/AccentureCareers | validated | 20 | None | 15.56 |  |
| Adobe | workday | adobe/external_experienced | validated | 20 | None | 10.65 |  |
| Applied Materials | workday | amat/External | validated | 20 | None | 12.07 |  |
| Aviva Canada | workday | aviva/External | validated | 20 | None | 10.84 |  |
| BDO | workday | bdo/BDO | validated | 20 | None | 10.53 |  |
| BMO | workday | bmo/External | validated | 20 | None | 8.8 |  |
| BlackBerry | workday | bb/BlackBerry | validated | 20 | None | 9.21 |  |
| Boeing | workday | boeing/EXTERNAL_CAREERS | validated | 20 | None | 10.55 |  |
| Brookfield | workday | brookfield/brookfield | validated | 20 | None | 10.73 |  |
| CAE | workday | cae/career | validated | 20 | None | 11.29 |  |
| CDPQ | workday | cdpq/CDPQ | validated | 20 | None | 10.2 |  |
| CIBC | workday | cibc/search | validated | 20 | None | 10.4 |  |
| CPP Investments | workday | cppib/cppinvestments | validated | 20 | None | 10.5 |  |
| Canadian Solar | workday | canadiansolar/CanadianSolar | validated | 20 | None | 8.15 |  |
| Canadian Tire | workday | canadiantirecorporation/Enterprise_External_Careers_Site | validated | 20 | None | 10.42 |  |
| Ciena | workday | ciena/Careers | validated | 20 | None | 9.94 |  |
| Cisco | workday | cisco/Cisco_Careers | validated | 20 | None | 7.72 |  |
| Citi | workday | citi/2 | validated | 20 | None | 12.03 |  |
| Dentsu | workday | dentsuaegis/DAN_GLOBAL | validated | 20 | None | 12.32 |  |
| Desjardins | workday | desjardins/Desjardins | validated | 20 | None | 9.93 |  |
| DocuSign | workday | docusign/External | unvalidated | 0 | None | 1.91 | HTTP 422 fetching https://docusign.wd5.myworkdayjobs.com/wday/cxs/docusign/External/jobs (triple rej |
| Enbridge | workday | enbridge/enbridge_careers | validated | 20 | None | 9.98 |  |
| FIS Global | workday | fis/SearchJobs | validated | 20 | None | 9.85 |  |
| HOOPP | workday | hoopp/HOOPP | validated | 20 | None | 9.48 |  |
| HP | workday | hp/ExternalCareerSite | validated | 20 | None | 11.73 |  |
| Intact Financial | workday | intactfc/intactfc | validated | 20 | None | 9.7 |  |
| Intel | workday | intel/External | validated | 20 | None | 10.16 |  |
| MLSE | workday | mlse/MLSE | validated | 20 | None | 10.44 |  |
| Magna International | workday | magna/Magna | validated | 20 | None | 12.33 |  |
| Manulife | workday | manulife/MFCJH_Jobs | validated | 20 | None | 11.14 |  |
| Mastercard | workday | mastercard/CorporateCareers | validated | 20 | None | 12.96 |  |
| Micron | workday | micron/External | validated | 20 | None | 11.36 |  |
| Moderna | workday | modernatx/M_tx | validated | 20 | None | 10.1 |  |
| Motorola Solutions | workday | motorolasolutions/Careers | validated | 20 | None | 10.6 |  |
| NVIDIA | workday | nvidia/NVIDIAExternalCareerSite | validated | 20 | None | 9.99 |  |
| Netflix | workday | netflix/Netflix | unvalidated | 0 | None | 1.62 | HTTP 422 fetching https://netflix.wd1.myworkdayjobs.com/wday/cxs/netflix/Netflix/jobs (triple reject |
| OLG | workday | olg/Careers | validated | 8 | None | 9.36 |  |
| OMERS | workday | omers/OMERS_External | validated | 20 | None | 13.74 |  |
| Ontario Teachers | workday | otppb/OntarioTeachers_Careers | validated | 20 | None | 11.19 |  |
| PC Financial | workday | myview/pc_financial | valid-empty | 0 | None | 10.81 | site resolves, no open roles |
| PSP Investments | workday | investpsp/psp_careers | validated | 20 | None | 10.66 |  |
| PayPal | workday | paypal/jobs | validated | 20 | None | 19.24 |  |
| Philips | workday | philips/jobs-and-careers | validated | 20 | None | 12.22 |  |
| Procore | workday | procore/Procore_External_Careers | validated | 20 | None | 7.88 |  |
| PwC | workday | pwc/Global_Experienced_Careers | validated | 20 | None | 10.57 |  |
| RBC | workday | rbc/RBCGLOBAL1 | validated | 20 | None | 9.01 |  |
| Rakuten | workday | rakuten/RakutenAsia | validated | 20 | None | 10.1 |  |
| Rapid7 | workday | mymoose/careers | validated | 20 | None | 7.33 |  |
| ResMed | workday | resmed/ResMed_External_Careers | validated | 20 | None | 7.35 |  |
| Rolls-Royce | workday | rollsroyce/rrpowersystemsearlycareer | validated | 20 | None | 7.19 |  |
| Salesforce | workday | salesforce/External_Career_Site | validated | 20 | None | 8.88 |  |
| ServiceNow | workday | servicenow/ServiceNowCareers | unvalidated | 0 | None | 1.21 | HTTP 422 fetching https://servicenow.wd1.myworkdayjobs.com/wday/cxs/servicenow/ServiceNowCareers/job |
| Sun Life | workday | sunlife/Experienced-Jobs | validated | 20 | None | 10.82 |  |
| TD Bank | workday | td/TD_Bank_Careers | validated | 20 | None | 10.49 |  |
| TELUS Health | workday | lifeworks/External | validated | 20 | None | 9.99 |  |
| TELUS International | workday | telusinternational/External | error | 0 | None | 1.46 | HTTP 403 fetching https://telusinternational.wd3.myworkdayjobs.com/wday/cxs/telusinternational/Exter |
| TMX Group | workday | tmx/TMX_Careers | validated | 20 | None | 10.82 |  |
| Target | workday | target/targetcareers | validated | 20 | None | 12.97 |  |
| Thomson Reuters | workday | thomsonreuters/External_Career_Site | validated | 20 | None | 9.51 |  |
| Uber | workday | uber/uberCareers | unvalidated | 0 | None | 0.92 | HTTP 422 fetching https://uber.wd5.myworkdayjobs.com/wday/cxs/uber/uberCareers/jobs (triple rejected |
| Workday | workday | workday/Workday | validated | 20 | None | 11.69 |  |
