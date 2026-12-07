// Mock-data adapter (PRD §14 D2: the Space demo is mock data only).
// Every screen works against this adapter with no live backend, and the
// demo fixtures in demo/fixtures/ are the same data in JSON form.
// All values are invented sample data, clearly labelled as such in the UI
// ("Demo data — no real jobs, no submissions"). Nothing here is a claim
// about real employers, real salaries, or real outcomes.

import type { ApprovalCardData, DashboardSummary, Lead, Settings, SourceHealth, TrackerRow } from "./types";

function breakdown(role: number, stack: number, proof: number, seniority: number, logistics: number, semantic: number) {
  return { role, stack, proof, seniority, logistics, semantic, penalties: [] };
}

export const MOCK_LEADS: Lead[] = [
  { id: "a1b2c3d4e5f6a7b8", title: "Software Engineer, Backend", company: "Example Health Co", industry: "Health tech", role_family: "Software engineering", location: "Remote (Nigeria)", work_mode: "remote", source: "Greenhouse", apply_url: "https://example.invalid/jobs/backend", date_posted: "2026-12-07", date_found: "2026-12-07", fit_score: 88, fit_breakdown: breakdown(14, 18, 16, 18, 10, 12), gate_passed: true, gate_reason: "", ghost_risk: "Low", salary_normalised: "90000 USD/yr" },
  { id: "b2c3d4e5f6a7b8c9", title: "Product Designer", company: "Example Fintech Ltd", industry: "Fintech", role_family: "Design", location: "Lagos, Nigeria", work_mode: "hybrid", source: "Lever", apply_url: "https://example.invalid/jobs/designer", date_posted: "2026-12-06", date_found: "2026-12-07", fit_score: 81, fit_breakdown: breakdown(13, 16, 14, 17, 9, 12), gate_passed: true, gate_reason: "", ghost_risk: "Low", salary_normalised: "75000 USD/yr" },
  { id: "c3d4e5f6a7b8c9d0", title: "DevOps Engineer", company: "Example Cloud Inc", industry: "Cloud infrastructure", role_family: "Software engineering", location: "Remote (Worldwide)", work_mode: "remote", source: "Ashby", apply_url: "https://example.invalid/jobs/devops", date_posted: "2026-12-05", date_found: "2026-12-06", fit_score: 74, fit_breakdown: breakdown(12, 15, 12, 15, 8, 12), gate_passed: true, gate_reason: "", ghost_risk: "Suspect", salary_normalised: null },
  { id: "d4e5f6a7b8c9d0e1", title: "Senior Product Manager", company: "Example Bank Plc", industry: "Banking", role_family: "Product", location: "Lagos, Nigeria", work_mode: "onsite", source: "Greenhouse", apply_url: "https://example.invalid/jobs/pm", date_posted: "2026-11-20", date_found: "2026-12-01", fit_score: 42, fit_breakdown: { ...breakdown(8, 9, 7, 5, 6, 7), penalties: [{ name: "seniority mismatch", points: -38 }] }, gate_passed: false, gate_reason: "Seniority mismatch: senior role, preference is mid.", ghost_risk: "Low", salary_normalised: "120000 USD/yr" },
  { id: "e5f6a7b8c9d0e1f2", title: "Junior Frontend Engineer", company: "Example Retail Group", industry: "Retail", role_family: "Software engineering", location: "Remote (Nigeria)", work_mode: "remote", source: "JSearch", apply_url: "https://example.invalid/jobs/frontend", date_posted: "2026-12-07", date_found: "2026-12-07", fit_score: 79, fit_breakdown: breakdown(13, 17, 15, 16, 8, 10), gate_passed: true, gate_reason: "", ghost_risk: "Low", salary_normalised: "55000 USD/yr" },
];

export const MOCK_APPROVALS: ApprovalCardData[] = MOCK_LEADS.filter((l) => l.fit_score !== null && l.fit_score >= 76 && l.gate_passed).map((lead, i) => ({
  id: `card-${lead.id.slice(0, 8)}`,
  lead,
  diff: {
    added: ["Led migration of the payments API to Go, cutting p95 latency by 40%.", "Built the onboarding flow used by 12,000 new accounts in Q3."],
    removed: ["Maintained the legacy reporting dashboard."],
    unchanged: ["BSc Computer Science, University of Lagos (2019).", "5 years building backend services in Go and Python."],
  },
  cover_letter_preview: `Dear ${lead.company} hiring team,\n\nI am applying for the ${lead.title} role because the work matches what I have spent the last five years doing: building backend services that stay up when traffic spikes. At my current role I led the payments API migration to Go, cutting p95 latency by 40%.\n\nI would welcome the chance to do the same for ${lead.company}.`,
  verification: { passed: true, reason: null },
  cost_usd: 0.046,
  diff_viewed: i === 0,
  status: "pending" as const,
}));

export const MOCK_TRACKER: TrackerRow[] = MOCK_LEADS.map((lead, i) => ({
  job_id: lead.id, position_title: lead.title, company: lead.company,
  industry: lead.industry, role_family: lead.role_family,
  location_work_mode: `${lead.location} (${lead.work_mode})`,
  source: lead.source, apply_url: lead.apply_url,
  date_posted: lead.date_posted, date_found: lead.date_found,
  date_applied: i === 0 ? "2026-12-06" : null,
  follow_up_date: i === 0 ? "2026-12-13" : null,
  last_update: lead.date_found,
  assessment_json: { fit_score: lead.fit_score, fit_breakdown: lead.fit_breakdown, gate_reason: lead.gate_reason, ghost_risk: lead.ghost_risk, priority: lead.fit_score !== null && lead.fit_score >= 76 ? "High" : "Normal" },
  salary_normalised: lead.salary_normalised,
  materials_json: { resume_pdf: null, resume_latex: null, cover_letter: null },
  contacts_json: { connections: "", contact_1: "", referral: "No" },
  status: (i === 0 ? "Submitted" : lead.gate_passed ? "Awaiting Approval" : "Discovered") as TrackerRow["status"],
  // The Submitted row went in through the employer's online form; the
  // rest went in with a résumé upload (see "Résumé Form?" column).
  resume_via_form: i === 0,
  notes: "",
}));

export const MOCK_SOURCES: SourceHealth[] = [
  { name: "Greenhouse", tier: "A", enabled: true, status: "healthy", last_run: "2026-12-07T03:00:00Z", leads_today: 42, failure_count: 0 },
  { name: "Lever", tier: "A", enabled: true, status: "healthy", last_run: "2026-12-07T03:00:00Z", leads_today: 31, failure_count: 0 },
  { name: "Ashby", tier: "A", enabled: true, status: "healthy", last_run: "2026-12-07T03:00:00Z", leads_today: 18, failure_count: 0 },
  { name: "Workday", tier: "A", enabled: false, status: "healthy", last_run: null, leads_today: 0, failure_count: 0 },
  { name: "SmartRecruiters", tier: "A", enabled: true, status: "degraded", last_run: "2026-12-06T21:00:00Z", leads_today: 0, failure_count: 3 },
  { name: "Workable", tier: "A", enabled: true, status: "healthy", last_run: "2026-12-07T03:00:00Z", leads_today: 9, failure_count: 0 },
  { name: "Recruitee", tier: "A", enabled: false, status: "healthy", last_run: null, leads_today: 0, failure_count: 0 },
  { name: "Personio", tier: "A", enabled: false, status: "healthy", last_run: null, leads_today: 0, failure_count: 0 },
  { name: "Breezy", tier: "A", enabled: false, status: "healthy", last_run: null, leads_today: 0, failure_count: 0 },
  { name: "RSS feeds", tier: "B", enabled: true, status: "healthy", last_run: "2026-12-07T03:00:00Z", leads_today: 12, failure_count: 0 },
  { name: "Hacker News Who is Hiring", tier: "B", enabled: true, status: "healthy", last_run: "2026-12-01T03:00:00Z", leads_today: 0, failure_count: 0 },
  { name: "JSearch", tier: "B", enabled: true, status: "healthy", last_run: "2026-12-07T03:00:00Z", leads_today: 27, failure_count: 0 },
  { name: "HiringCafe", tier: "link-out", enabled: false, status: "healthy", last_run: null, leads_today: 0, failure_count: 0 },
];

export const MOCK_SETTINGS: Settings = {
  roles: ["Software Engineer", "Backend Engineer"], locations: ["Remote", "Lagos, Nigeria"],
  seniority: "mid", salary_min: 50000, salary_currency: "USD", daily_cap: 100,
  heartbeat_per_day: 5, heartbeat_times: ["07:00", "10:00", "13:00", "16:00", "19:00"],
  notifications_enabled: false, notify_approvals: false, notify_digest: false,
  notify_submitted: false, notify_new_roles: false,
  notify_quiet_start: "22:00", notify_quiet_end: "07:00",
  llm_budget_usd_per_day: 5.0,
  llm_provider: "anthropic", llm_model: "", llm_key_present: false,
  cli_backend: null, autonomy_level: "L1",
};

export const MOCK_SUMMARY: DashboardSummary = {
  pending_approvals: 3, applications_this_week: 4, response_rate: null,
  fit_distribution: [
    { band: "90–100 excellent", count: 0 },
    { band: "76–89 strong", count: 3 },
    { band: "60–75 plausible", count: 1 },
    { band: "40–59 weak", count: 1 },
    { band: "0–39 wrong field", count: 0 },
  ],
  weekly_measure: { low: 20, high: 50 },
};

/** "Watch it think" event stream — mock shapes of the real /ws/events feed. */
export const MOCK_EVENTS = [
  { type: "lead.discovered", payload: { source: "Greenhouse", title: "Software Engineer, Backend", company: "Example Health Co" } },
  { type: "lead.gated", payload: { id: "a1b2c3d4e5f6a7b8", passed: true, reason: "" } },
  { type: "application.tailored", payload: { id: "a1b2c3d4e5f6a7b8", cost_usd: 0.046 } },
  { type: "application.awaiting_approval", payload: { id: "a1b2c3d4e5f6a7b8", fit_score: 88 } },
];
