// HireMeOrElse frontend — shared types.
// Mirrors docs/API-CONTRACT.md §2 and the P0 dataclasses
// (hiremeorelse.models / db.TRACKER_COLUMNS). Single source of truth for
// the UI; the sidecar must return exactly these shapes.

export type Status =
  | "Discovered"
  | "Gate Passed"
  | "Ranked"
  | "Tailoring"
  | "Awaiting Approval"
  | "Approved"
  | "Submitted"
  | "Interview"
  | "Rejected"
  | "Offer"
  | "Withdrawn"
  | "Manual Submission Required";

export const STATUSES: Status[] = [
  "Discovered", "Gate Passed", "Ranked", "Tailoring", "Awaiting Approval",
  "Approved", "Submitted", "Interview", "Rejected", "Offer", "Withdrawn",
  "Manual Submission Required",
];

export interface FitBreakdown {
  role: number; stack: number; proof: number;
  seniority: number; logistics: number; semantic: number;
  penalties: { name: string; points: number }[];
}

export type GhostRisk = "Low" | "Suspect";

export interface Lead {
  id: string; title: string; company: string; industry: string;
  role_family: string; location: string;
  work_mode: "onsite" | "hybrid" | "remote";
  source: string; apply_url: string; date_posted: string; date_found: string;
  fit_score: number | null; fit_breakdown: FitBreakdown | null;
  gate_passed: boolean | null; gate_reason: string;
  ghost_risk: GhostRisk; salary_normalised: string | null;
}

export interface ApprovalCardData {
  id: string; lead: Lead;
  diff: { added: string[]; removed: string[]; unchanged: string[] };
  cover_letter_preview: string;
  verification: { passed: boolean; reason: string | null };
  cost_usd: number; diff_viewed: boolean;
  status: "pending" | "approved" | "rejected";
}

export interface TrackerRow {
  job_id: string; position_title: string; company: string; industry: string;
  role_family: string; location_work_mode: string; source: string;
  apply_url: string; date_posted: string; date_found: string;
  date_applied: string | null; follow_up_date: string | null;
  last_update: string;
  assessment_json: { fit_score: number | null; fit_breakdown: FitBreakdown | null;
    gate_reason: string; ghost_risk: GhostRisk; priority: string };
  salary_normalised: string | null;
  materials_json: { resume_pdf: string | null; resume_latex: string | null; cover_letter: string | null };
  contacts_json: { connections: string; contact_1: string; referral: string };
  status: Status; resume_via_form: boolean; notes: string;
}

// The 20 tracker columns, in spreadsheet order (P0 db.TRACKER_COLUMNS).
export const TRACKER_COLUMNS = [
  "job_id", "position_title", "company", "industry", "role_family",
  "location_work_mode", "source", "apply_url", "date_posted", "date_found",
  "date_applied", "follow_up_date", "last_update", "assessment_json",
  "salary_normalised", "materials_json", "contacts_json", "status",
  "resume_via_form", "notes",
] as const;

export interface SourceHealth {
  name: string; tier: "A" | "B" | "C" | "link-out";
  enabled: boolean; status: "healthy" | "degraded" | "down";
  last_run: string | null; leads_today: number; failure_count: number;
}

export interface DashboardSummary {
  pending_approvals: number; applications_this_week: number;
  response_rate: number | null; // null until at least one response is recorded
  fit_distribution: { band: string; count: number }[];
  weekly_measure: { low: number; high: number };
}

export interface NotificationEvent {
  id: string;
  kind: "approvals" | "digest" | "submitted" | "new_roles" | "test";
  title: string;
  body: string;
  created_at: string;
  dedup_key: string;
}

export interface Settings {
  roles: string[]; locations: string[]; seniority: "entry" | "junior" | "mid" | "senior";
  salary_min: number | null; salary_currency: string; daily_cap: number;
  heartbeat_per_day: number; heartbeat_times: string[];
  llm_budget_usd_per_day: number;
  llm_provider: string; llm_model: string; llm_key_present: boolean;
  cli_backend: string | null; autonomy_level: "L1" | "L2" | "L3";
  // Native desktop notifications (opt-in; everything defaults off).
  notifications_enabled: boolean; notify_approvals: boolean;
  notify_digest: boolean; notify_submitted: boolean; notify_new_roles: boolean;
  notify_quiet_start: string; notify_quiet_end: string;
}

/** WhatsApp channel status (channels.whatsapp). The token is never
    returned — only token_present true/false. `missing` lists what is
    still needed before the channel can send; `setup_guide` is the
    in-app "?" guide text. */
export interface WhatsAppStatus {
  enabled: boolean; phone_number_id: string; recipient: string;
  template_name: string; test_template_name: string;
  notify_digest: boolean; notify_approvals: boolean;
  notify_submission: boolean; notify_new_role: boolean;
  token_present: boolean; ready: boolean; missing: string[];
  setup_guide: string;
}

export type WhatsAppPatch = Partial<Omit<WhatsAppStatus, "token_present" | "ready" | "missing" | "setup_guide">>;

/** Telegram channel settings (opt-in, independent of email + notifications).
    The bot token is NEVER in this shape — it lives in the OS keychain only. */
export interface TelegramSettings {
  chat_id: string; enabled: boolean;
  send_digest: boolean; send_approvals: boolean;
  send_submissions: boolean; send_new_roles: boolean;
  linked: boolean; token_present: boolean;
}

export function fitBand(score: number | null): string {
  if (score === null) return "unscored";
  if (score >= 90) return "excellent";
  if (score >= 76) return "strong";
  if (score >= 60) return "plausible";
  if (score >= 40) return "weak";
  return "wrong field";
}

/** Next action is auto-suggested from status + dates, never stored (PRD §10). */
export function suggestNextAction(row: TrackerRow, today = new Date()): string {
  if (row.status === "Awaiting Approval") return "Review the diff and approve, edit, or reject.";
  if (row.status === "Approved") return "Submit, or wait for the next submission window.";
  if (row.status === "Manual Submission Required") return "Open the employer's page and submit with the downloaded PDF.";
  if (row.status === "Submitted" && row.follow_up_date) {
    const quietDays = Math.floor((today.getTime() - new Date(row.date_applied ?? row.date_found).getTime()) / 86400000);
    if (quietDays >= 10) return "10 days quiet — draft a follow-up (draft only, never sent automatically).";
    return `Follow up on ${row.follow_up_date} if there is no reply.`;
  }
  if (row.status === "Interview") return "Prepare with the interview prep notes for this role.";
  return "No action needed.";
}
