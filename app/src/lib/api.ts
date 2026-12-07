// API client: one interface, two adapters.
// - SidecarApi: the real Python sidecar over http://127.0.0.1:8765
//   (docs/API-CONTRACT.md). This is the DEFAULT: the desktop app
//   ships with the sidecar, and the Tauri shell spawns it on startup.
// - MockApi: in-memory mock data, DEV/DEMO ONLY — explicit opt-in
//   with VITE_HME_API=mock (Space demo, frontend dev without a
//   backend). It serves invented sample data, submission is disabled,
//   and the UI labels it "Demo data". Never the default: the desktop
//   build used to ship mock by default because nothing ever set
//   VITE_HME_API=sidecar (approval wiring, 7 Dec 2026).
// The UI never knows which adapter it talks to.

import type { ApprovalCardData, DashboardSummary, NotificationEvent, Settings, SourceHealth, TelegramSettings, TrackerRow, WhatsAppPatch, WhatsAppStatus } from "./types";
import { MOCK_APPROVALS, MOCK_SETTINGS, MOCK_SOURCES, MOCK_SUMMARY, MOCK_TRACKER } from "./mockData";

export interface ApiClient {
  getSummary(): Promise<DashboardSummary>;
  getTracker(): Promise<TrackerRow[]>;
  updateTracker(jobId: string, patch: Partial<TrackerRow>): Promise<TrackerRow>;
  exportTracker(format: "csv" | "json"): Promise<string>;
  getApprovals(): Promise<ApprovalCardData[]>;
  markDiffViewed(id: string): Promise<void>;
  approve(id: string): Promise<void>;
  reject(id: string, reason: string): Promise<void>;
  batchApprove(ids: string[]): Promise<{ approved: string[]; blocked: Record<string, string> }>;
  getSources(): Promise<SourceHealth[]>;
  setSourceEnabled(name: string, enabled: boolean): Promise<void>;
  getSettings(): Promise<Settings>;
  updateSettings(patch: Partial<Settings>): Promise<Settings>;
  getWhatsApp(): Promise<WhatsAppStatus>;
  updateWhatsApp(patch: WhatsAppPatch): Promise<WhatsAppStatus>;
  testWhatsApp(): Promise<{ sent: boolean; message_id: string | null }>;
  sendWhatsAppDigest(): Promise<{ sent: boolean; message_id: string | null }>;
  getTelegramSettings(): Promise<TelegramSettings>;
  getTelegramChats(): Promise<{ chat_id: string; title: string }[]>;
  updateTelegramSettings(patch: Partial<TelegramSettings>): Promise<TelegramSettings>;
  /** Link the user's own Telegram bot. The token goes to the OS keychain
      via the Rust backend and is never returned by any call. */
  linkTelegram(botToken: string, chatId: string): Promise<{ linked: boolean; bot_username: string | null }>;
  unlinkTelegram(): Promise<void>;
  sendTelegramTest(): Promise<void>;
  getDueNotifications(): Promise<NotificationEvent[]>;
  ackNotification(id: string): Promise<void>;
  sendTestNotification(): Promise<NotificationEvent>;
}

const SIDECAR = "http://127.0.0.1:8765/api/v1";

async function sidecar<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${SIDECAR}${path}`, { headers: { "Content-Type": "application/json" }, ...init });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.error?.message ?? `Sidecar request failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export class SidecarApi implements ApiClient {
  getSummary = () => sidecar<DashboardSummary>("/dashboard/summary");
  getTracker = () => sidecar<TrackerRow[]>("/tracker");
  updateTracker = (jobId: string, patch: Partial<TrackerRow>) =>
    sidecar<TrackerRow>(`/tracker/${jobId}`, { method: "PATCH", body: JSON.stringify(patch) });
  exportTracker = async (format: "csv" | "json") => {
    const res = await fetch(`${SIDECAR}/tracker/export?format=${format}`);
    if (!res.ok) throw new Error("Export failed");
    return res.text();
  };
  getApprovals = () => sidecar<ApprovalCardData[]>("/approvals");
  markDiffViewed = (id: string) => sidecar<void>(`/approvals/${id}/viewed`, { method: "POST" });
  approve = (id: string) => sidecar<void>(`/approvals/${id}/approve`, { method: "POST" });
  reject = (id: string, reason: string) => sidecar<void>(`/approvals/${id}/reject`, { method: "POST", body: JSON.stringify({ reason }) });
  batchApprove = (ids: string[]) => sidecar<{ approved: string[]; blocked: Record<string, string> }>("/approvals/batch-approve", { method: "POST", body: JSON.stringify({ ids }) });
  getSources = () => sidecar<SourceHealth[]>("/sources");
  setSourceEnabled = (name: string, enabled: boolean) => sidecar<void>(`/sources/${encodeURIComponent(name)}`, { method: "PATCH", body: JSON.stringify({ enabled }) });
  getSettings = () => sidecar<Settings>("/settings");
  updateSettings = (patch: Partial<Settings>) => sidecar<Settings>("/settings", { method: "PATCH", body: JSON.stringify(patch) });
  getWhatsApp = () => sidecar<WhatsAppStatus>("/channels/whatsapp");
  updateWhatsApp = (patch: WhatsAppPatch) => sidecar<WhatsAppStatus>("/channels/whatsapp", { method: "PATCH", body: JSON.stringify(patch) });
  testWhatsApp = () => sidecar<{ sent: boolean; message_id: string | null }>("/channels/whatsapp/test", { method: "POST", body: "{}" });
  sendWhatsAppDigest = () => sidecar<{ sent: boolean; message_id: string | null }>("/channels/whatsapp/send-digest", { method: "POST", body: "{}" });
  getTelegramSettings = () => sidecar<TelegramSettings>("/telegram/settings");
  getTelegramChats = () => sidecar<{ chat_id: string; title: string }[]>("/telegram/chats");
  updateTelegramSettings = (patch: Partial<TelegramSettings>) =>
    sidecar<TelegramSettings>("/telegram/settings", { method: "PATCH", body: JSON.stringify(patch) });
  linkTelegram = async (botToken: string, chatId: string) => {
    // The token goes to the OS keychain through the Rust backend, never
    // to the sidecar directly from the UI: keychain_set stores it, then
    // telegram_handshake hands it to the sidecar over loopback. Both
    // calls need the desktop app — in a plain browser (demo) they fail
    // with a clear message instead of a silent no-op.
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("keychain_set", { provider: "telegram", secret: botToken });
    const result = await invoke<{ linked: boolean; bot_username: string | null }>(
      "telegram_handshake", { chatId });
    return result;
  };
  unlinkTelegram = async () => {
    const { invoke } = await import("@tauri-apps/api/core");
    await invoke("keychain_delete", { provider: "telegram" });
    await sidecar<void>("/telegram/unlink", { method: "POST" });
  };
  sendTelegramTest = () => sidecar<void>("/telegram/test", { method: "POST" });
  getDueNotifications = async () => {
    const res = await sidecar<{ enabled: boolean; events: NotificationEvent[] }>("/notifications/due");
    return res.events;
  };
  ackNotification = (id: string) =>
    sidecar<void>(`/notifications/due/${encodeURIComponent(id)}/ack`, { method: "POST" });
  sendTestNotification = async () => {
    const res = await sidecar<{ event: NotificationEvent }>("/notifications/test", { method: "POST" });
    return res.event;
  };
}

/** Mock adapter (DEV/DEMO ONLY): local state seeded from mockData;
    approve/reject mutate it. Invented sample data, submission
    disabled — see demo/README.md. Only selected explicitly with
    VITE_HME_API=mock; never the production default. */
export class MockApi implements ApiClient {
  private tracker = structuredClone(MOCK_TRACKER);
  private approvals = structuredClone(MOCK_APPROVALS);
  private sources = structuredClone(MOCK_SOURCES);
  private settings = structuredClone(MOCK_SETTINGS);
  private whatsapp: WhatsAppStatus = {
    enabled: false, phone_number_id: "", recipient: "",
    template_name: "hiremeorelse_digest", test_template_name: "hello_world",
    notify_digest: true, notify_approvals: true,
    notify_submission: true, notify_new_role: true,
    token_present: false, ready: false,
    missing: ["channel is off: turn on WhatsApp in Settings"],
    setup_guide: "WhatsApp linking needs a Meta Business portfolio, a Meta app with the WhatsApp product, a phone number, and a permanent System User token. See the in-app guide in the desktop app — demo mode cannot send real WhatsApp messages.",
  };

  async getSummary(): Promise<DashboardSummary> {
    return { ...MOCK_SUMMARY, pending_approvals: this.approvals.filter((a) => a.status === "pending").length };
  }
  async getTracker(): Promise<TrackerRow[]> { return structuredClone(this.tracker); }
  async updateTracker(jobId: string, patch: Partial<TrackerRow>): Promise<TrackerRow> {
    const row = this.tracker.find((r) => r.job_id === jobId);
    if (!row) throw new Error(`Unknown job id: ${jobId}`);
    Object.assign(row, patch, { last_update: new Date().toISOString().slice(0, 10) });
    return structuredClone(row);
  }
  async exportTracker(format: "csv" | "json"): Promise<string> {
    if (format === "json") return JSON.stringify(this.tracker, null, 2);
    const cols = ["job_id", "position_title", "company", "status", "source", "apply_url", "date_posted", "date_applied"];
    const esc = (v: unknown) => `"${String(v ?? "").replaceAll('"', '""')}"`;
    return [cols.join(","), ...this.tracker.map((r) => cols.map((c) => esc((r as unknown as Record<string, unknown>)[c])).join(","))].join("\n");
  }
  async getApprovals(): Promise<ApprovalCardData[]> { return structuredClone(this.approvals); }
  async markDiffViewed(id: string): Promise<void> {
    const card = this.approvals.find((a) => a.id === id);
    if (card) card.diff_viewed = true;
  }
  async approve(id: string): Promise<void> {
    const card = this.approvals.find((a) => a.id === id);
    if (!card) throw new Error(`Unknown approval: ${id}`);
    // Mock mode: submission is disabled. Approval records the decision
    // only; nothing is sent anywhere (see demo/README.md).
    card.status = "approved";
  }
  async reject(id: string, _reason: string): Promise<void> {
    const card = this.approvals.find((a) => a.id === id);
    if (card) card.status = "rejected";
  }
  async batchApprove(ids: string[]): Promise<{ approved: string[]; blocked: Record<string, string> }> {
    const approved: string[] = []; const blocked: Record<string, string> = {};
    for (const id of ids) {
      const card = this.approvals.find((a) => a.id === id);
      if (!card) { blocked[id] = "unknown approval"; continue; }
      if (!card.diff_viewed) { blocked[id] = "diff not reviewed yet"; continue; }
      card.status = "approved"; approved.push(id);
    }
    return { approved, blocked };
  }
  async getSources(): Promise<SourceHealth[]> { return structuredClone(this.sources); }
  async setSourceEnabled(name: string, enabled: boolean): Promise<void> {
    const s = this.sources.find((x) => x.name === name);
    if (s) s.enabled = enabled;
  }
  async getSettings(): Promise<Settings> { return structuredClone(this.settings); }
  async updateSettings(patch: Partial<Settings>): Promise<Settings> {
    if (patch.daily_cap !== undefined && (patch.daily_cap < 1 || patch.daily_cap > 100)) {
      throw new Error("daily_cap must be between 1 and 100");
    }
    if (patch.heartbeat_per_day !== undefined && (patch.heartbeat_per_day < 1 || patch.heartbeat_per_day > 5)) {
      throw new Error("heartbeat_per_day must be between 1 and 5");
    }
    if (patch.heartbeat_times !== undefined) {
      const ok = patch.heartbeat_times.length >= 1 && patch.heartbeat_times.length <= 5
        && patch.heartbeat_times.every((t) => /^([01]\d|2[0-3]):[0-5]\d$/.test(t));
      if (!ok) throw new Error("heartbeat_times must hold 1–5 HH:MM times");
      patch = { ...patch, heartbeat_per_day: patch.heartbeat_times.length };
    }
    Object.assign(this.settings, patch);
    return structuredClone(this.settings);
  }
  async getWhatsApp(): Promise<WhatsAppStatus> {
    return structuredClone(this.whatsapp);
  }
  async updateWhatsApp(patch: WhatsAppPatch): Promise<WhatsAppStatus> {
    if (patch.recipient !== undefined && !/^\+?[1-9]\d{7,14}$/.test(patch.recipient.trim())) {
      throw new Error("bad WhatsApp recipient: use international format, e.g. +2348012345678");
    }
    if (patch.template_name !== undefined && !/^[a-z0-9_]{1,512}$/.test(patch.template_name)) {
      throw new Error("bad WhatsApp template name: lowercase letters, digits and _ only");
    }
    Object.assign(this.whatsapp, patch);
    return structuredClone(this.whatsapp);
  }
  async testWhatsApp(): Promise<{ sent: boolean; message_id: string | null }> {
    // Demo mode cannot send real WhatsApp messages — say so plainly
    // instead of pretending a test message was sent.
    throw new Error("WhatsApp test send is disabled in demo mode: link the channel in the desktop app.");
  }
  async sendWhatsAppDigest(): Promise<{ sent: boolean; message_id: string | null }> {
    throw new Error("WhatsApp digest send is disabled in demo mode: link the channel in the desktop app.");
  }
  // Demo mode: Telegram linking is disabled — the demo sends nothing
  // anywhere (see demo/README.md). The section in Settings explains this.
  async getTelegramSettings(): Promise<TelegramSettings> {
    return { chat_id: "", enabled: false, send_digest: true, send_approvals: true,
      send_submissions: true, send_new_roles: true, linked: false, token_present: false };
  }
  async getTelegramChats(): Promise<{ chat_id: string; title: string }[]> { return []; }
  async updateTelegramSettings(patch: Partial<TelegramSettings>): Promise<TelegramSettings> {
    const current = await this.getTelegramSettings();
    return { ...current, ...patch };
  }
  async linkTelegram(): Promise<{ linked: boolean; bot_username: string | null }> {
    throw new Error("Telegram linking is disabled in the demo — it sends nothing anywhere. Use the desktop app.");
  }
  async unlinkTelegram(): Promise<void> { return; }
  async sendTelegramTest(): Promise<void> {
    throw new Error("Telegram is disabled in the demo — it sends nothing anywhere. Use the desktop app.");
  }
  // Demo mode has no OS notification centre: nothing is due, and the
  // test button returns a canned event so the UI can show what would
  // be sent — without sending anything.
  async getDueNotifications(): Promise<NotificationEvent[]> { return []; }
  async ackNotification(_id: string): Promise<void> { return; }
  async sendTestNotification(): Promise<NotificationEvent> {
    return {
      id: "demo-test", kind: "test",
      title: "HireMeOrElse test notification",
      body: "Desktop notifications are working. This is only a test — nothing was sent anywhere.",
      created_at: new Date().toISOString(), dedup_key: "demo-test",
    };
  }
}

export function createApi(): ApiClient {
  // Default is the real sidecar: the desktop app spawns it on startup
  // and the build never sets VITE_HME_API, so an unset variable must
  // mean "real backend", not "demo data". Mock is an explicit dev/demo
  // opt-in only: VITE_HME_API=mock.
  return import.meta.env.VITE_HME_API === "mock" ? new MockApi() : new SidecarApi();
}
