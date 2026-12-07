import { useEffect, useState } from "react";
import { invoke, isTauri } from "@tauri-apps/api/core";
import type { ApiClient } from "../lib/api";
import { deliverDueNotifications, notificationPermission, type NotificationPermission } from "../lib/notifications";
import type { Settings, TelegramSettings, WhatsAppStatus } from "../lib/types";

const TELEGRAM_GUIDE_STEPS = [
  "Open Telegram on your phone or computer.",
  "Search for @BotFather (Telegram's own bot-maker — the one with the blue checkmark) and open the chat.",
  "Send /newbot. BotFather will ask you two things: first a display name for your bot (for example “My Job Alerts”), then a username that ends in “bot” (for example my_job_alerts_bot).",
  "BotFather replies with a token — a long code with a colon in it. Copy it. Treat it like a password: never share it with anyone, and never paste it anywhere except here.",
  "Open a chat with your new bot (tap its username) and send any message, for example “hello”. This is how the bot learns your chat exists.",
  "Find your chat ID: either open a chat with @userinfobot and send any message — it replies with your ID (a number) — or link the bot below first, then tap “Find my chat” and pick your chat from the list.",
  "Paste the token and the chat ID into the fields below and tap Link. HireMeOrElse checks the token and sends you a test message. If it arrives, you are linked.",
  "If you ever want to stop, tap Unlink. The token is deleted from this computer and the bot stops messaging you. You can also block the bot in Telegram.",
];

const CLI_TOS_WARNING =
  "This backend routes your consumer CLI subscription through its command-line tool. " +
  "Providers do not officially bless re-exposing a consumer subscription this way. " +
  "Account-suspension risk and opaque usage caps land on YOUR paid account. " +
  "Use only if you accept that risk. This backend is opt-in only and is never the default.";

const PROVIDERS = ["anthropic", "openai", "google", "openrouter", "ollama"];
const CLI_BACKENDS = ["claude-code", "codex", "gemini", "copilot"];

/** Settings (PRD §13): LLM provider/model, keys (masked — the frontend
    never sees a raw key; storage is the Rust keychain, backend only),
    master resume upload, preferences, submission behaviour L1/L2/L3. */
export default function SettingsPage({ api }: { api: ApiClient }) {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [whatsapp, setWhatsapp] = useState<WhatsAppStatus | null>(null);
  const [waToken, setWaToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [telegram, setTelegram] = useState<TelegramSettings | null>(null);
  const [showTelegramGuide, setShowTelegramGuide] = useState(false);
  const [botToken, setBotToken] = useState("");
  const [chatId, setChatId] = useState("");
  const [telegramChats, setTelegramChats] = useState<{ chat_id: string; title: string }[]>([]);
  const [permission, setPermission] = useState<NotificationPermission>("prompt");
  const isMock = import.meta.env.VITE_HME_API === "mock";

  useEffect(() => {
    api.getSettings().then(setSettings).catch((e: Error) => setError(e.message));
    api.getWhatsApp().then(setWhatsapp).catch((e: Error) => setError(e.message));
    api.getTelegramSettings().then((t) => { setTelegram(t); setChatId(t.chat_id); }).catch(() => undefined);
  }, [api]);

  useEffect(() => {
    notificationPermission().then(setPermission).catch(() => setPermission("unavailable"));
  }, []);

  async function sendTestNotification() {
    try {
      const event = await api.sendTestNotification();
      if (isMock) {
        setNotice("Demo mode: no OS notification is sent. The test event would read: “" + event.title + "”.");
        return;
      }
      // Deliver it right away through the OS notification centre.
      await deliverDueNotifications(api);
      setNotice("Test notification sent — check your notification centre.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function save(patch: Partial<Settings>) {
    try {
      const updated = await api.updateSettings(patch);
      setSettings(updated);
      setNotice("Settings saved.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function saveWhatsApp(patch: Parameters<ApiClient["updateWhatsApp"]>[0]) {
    try {
      const updated = await api.updateWhatsApp(patch);
      setWhatsapp(updated);
      setNotice("WhatsApp settings saved.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function saveTelegram(patch: Partial<TelegramSettings>) {
    try {
      const updated = await api.updateTelegramSettings(patch);
      setTelegram(updated);
      setNotice("Telegram settings saved.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  /** Store the WhatsApp token in the OS keychain (Rust backend,
      provider "whatsapp") — the frontend never sees it again, and
      the sidecar receives it from the keychain at startup. In the
      demo (no Tauri shell) the invoke fails and the error says so. */
  async function saveWhatsAppToken() {
    if (!waToken.trim()) { setError("Paste the permanent System User token first."); return; }
    try {
      await invoke("keychain_set", { provider: "whatsapp", secret: waToken });
      setWaToken("");
      const updated = await api.getWhatsApp();
      setWhatsapp(updated);
      setNotice("WhatsApp token saved in the OS keychain. Restart the app so the sidecar picks it up, then tap Link.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function linkTelegram() {
    try {
      const result = await api.linkTelegram(botToken.trim(), chatId.trim());
      setBotToken("");
      const updated = await api.getTelegramSettings();
      setTelegram(updated);
      setNotice(result.bot_username
        ? `Telegram linked — @${result.bot_username} sent you a test message.`
        : "Telegram linked — a test message was sent.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function linkWhatsApp() {
    try {
      const result = await api.testWhatsApp();
      setNotice(`WhatsApp linked — test message sent (message ${result.message_id ?? "unknown"}). Now create your hiremeorelse_digest template for digests.`);
      setWhatsapp(await api.getWhatsApp());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function unlinkTelegram() {
    try {
      await api.unlinkTelegram();
      const updated = await api.getTelegramSettings();
      setTelegram(updated);
      setNotice("Telegram unlinked — the bot token was deleted from this computer.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function testTelegram() {
    try {
      await api.sendTelegramTest();
      setNotice("Test message sent — check Telegram.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function findTelegramChats() {
    try {
      const chats = await api.getTelegramChats();
      setTelegramChats(chats);
      if (chats.length === 0) setNotice("No chats found yet — message your bot first, then try again.");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  if (error) return <p role="alert">Could not load settings: {error}</p>;
  if (!settings) return <p>Loading…</p>;

  return (
    <div className="fade-in">
      <h1 style={{ fontSize: 28, marginBottom: 8 }}>Settings</h1>
      {notice && <p role="status" style={{ color: "#16a34a" }}>{notice}</p>}

      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>Language model</h2>
        <label style={{ display: "block", marginBottom: 12 }}>Provider{" "}
          <select value={settings.llm_provider} onChange={(e) => save({ llm_provider: e.target.value })}>
            {PROVIDERS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </label>
        <label style={{ display: "block", marginBottom: 12 }}>Model (never hardcoded — type the model ID, or pick from the live catalog){" "}
          <input value={settings.llm_model} placeholder="e.g. your-model-id-here" onChange={(e) => save({ llm_model: e.target.value })} />
        </label>
        <p style={{ color: "#4b5565" }}>
          API key: {settings.llm_key_present ? "saved in the OS keychain." : "not saved."}{" "}
          Keys are stored in the OS keychain by the Rust backend. This screen never shows a raw key.
          In the desktop app, entering a key here calls the keychain command; in demo mode the key field is disabled.
        </p>
        <label style={{ display: "block", marginBottom: 12 }}>Daily LLM budget cap (USD, hard stop){" "}
          <input type="number" min={0} step={0.5} value={settings.llm_budget_usd_per_day}
            onChange={(e) => save({ llm_budget_usd_per_day: Number(e.target.value) })} />
        </label>
        <label style={{ display: "block" }}>CLI-subscription backend (opt-in only){" "}
          <select value={settings.cli_backend ?? ""} onChange={(e) => save({ cli_backend: e.target.value || null })}>
            <option value="">None (API keys only)</option>
            {CLI_BACKENDS.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        {settings.cli_backend && (
          <p role="alert" style={{ background: "#fef3c7", border: "1px solid #f59e0b", borderRadius: 8, padding: 12 }}>
            {CLI_TOS_WARNING}
          </p>
        )}
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>Master resume</h2>
        <p style={{ color: "#4b5565" }}>
          The master resume is immutable and the only source of facts: no claim appears in a tailored
          document unless it is traceable to it. Upload a PDF, DOCX, or plain text.
        </p>
        <input type="file" accept=".pdf,.docx,.txt" aria-label="Upload master resume" />
        <p style={{ color: "#4b5565", fontSize: 13 }}>Template: Jake&apos;s Resume (LaTeX canonical, Typst preview). Verification runs on every compiled PDF.</p>
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>Preferences</h2>
        <label style={{ display: "block", marginBottom: 12 }}>Roles (comma-separated){" "}
          <input value={settings.roles.join(", ")} onChange={(e) => save({ roles: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
        </label>
        <label style={{ display: "block", marginBottom: 12 }}>Locations (comma-separated){" "}
          <input value={settings.locations.join(", ")} onChange={(e) => save({ locations: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
        </label>
        <label style={{ display: "block", marginBottom: 12 }}>Seniority{" "}
          <select value={settings.seniority} onChange={(e) => save({ seniority: e.target.value as Settings["seniority"] })}>
            <option value="entry">entry</option><option value="junior">junior</option>
            <option value="mid">mid</option><option value="senior">senior</option>
          </select>
        </label>
        <label style={{ display: "block", marginBottom: 12 }}>Minimum salary ({settings.salary_currency}){" "}
          <input type="number" min={0} value={settings.salary_min ?? ""} onChange={(e) => save({ salary_min: e.target.value ? Number(e.target.value) : null })} />
        </label>
        <label style={{ display: "block", marginBottom: 12 }}>Daily cap (1–100; a ceiling, never a quota){" "}
          <input type="number" min={1} max={100} value={settings.daily_cap} onChange={(e) => save({ daily_cap: Number(e.target.value) })} />
        </label>
        <p style={{ color: "#4b5565" }}>
          Heartbeat digests per day: {settings.heartbeat_times.length} (from the times below — the count follows the times, 1–5).
        </p>
        <label style={{ display: "block" }}>Heartbeat times (comma-separated HH:MM, 1–5 — the digests go out at these local times){" "}
          <input value={settings.heartbeat_times.join(", ")} onChange={(e) => save({ heartbeat_times: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
        </label>
        <p style={{ color: "#4b5565" }}>
          Desktop notifications are the recommended reminder channel — see below. Email digests stay opt-in and unchanged.
        </p>
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>Desktop notifications</h2>
        <p style={{ color: "#4b5565" }}>
          Reminders as native desktop notifications — no server, no account, nothing leaves your machine.
          Off by default; a notification carries counts and role titles only, never CV text or keys.
        </p>
        {permission === "denied" && (
          <p role="alert" style={{ background: "#fef3c7", border: "1px solid #f59e0b", borderRadius: 8, padding: 12 }}>
            Notifications are blocked for HireMeOrElse in your OS settings — enable them there to receive reminders.
          </p>
        )}
        <label style={{ display: "block", marginBottom: 12 }}>
          <input type="checkbox" checked={settings.notifications_enabled}
            onChange={(e) => save({ notifications_enabled: e.target.checked })} />{" "}
          Enable desktop notifications
        </label>
        <fieldset disabled={!settings.notifications_enabled} style={{ border: "none", padding: 0, margin: 0 }}>
          <label style={{ display: "block", marginBottom: 8 }}>
            <input type="checkbox" checked={settings.notify_approvals}
              onChange={(e) => save({ notify_approvals: e.target.checked })} />{" "}
            Applications waiting for approval
          </label>
          <label style={{ display: "block", marginBottom: 8 }}>
            <input type="checkbox" checked={settings.notify_digest}
              onChange={(e) => save({ notify_digest: e.target.checked })} />{" "}
            Digest ready (at the heartbeat times above)
          </label>
          <label style={{ display: "block", marginBottom: 8 }}>
            <input type="checkbox" checked={settings.notify_submitted}
              onChange={(e) => save({ notify_submitted: e.target.checked })} />{" "}
            An application was submitted
          </label>
          <label style={{ display: "block", marginBottom: 12 }}>
            <input type="checkbox" checked={settings.notify_new_roles}
              onChange={(e) => save({ notify_new_roles: e.target.checked })} />{" "}
            A new role matching your filters appeared
          </label>
          <label style={{ display: "block", marginBottom: 12 }}>Quiet hours — no notifications between{" "}
            <input type="time" value={settings.notify_quiet_start}
              onChange={(e) => save({ notify_quiet_start: e.target.value })} />{" "}and{" "}
            <input type="time" value={settings.notify_quiet_end}
              onChange={(e) => save({ notify_quiet_end: e.target.value })} />
          </label>
        </fieldset>
        <button type="button" onClick={sendTestNotification}>Send test notification</button>
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>WhatsApp <span style={{ color: "#4b5565", fontSize: 13 }}>(opt-in — off until you turn it on)</span></h2>
        {whatsapp === null ? <p>Loading…</p> : (
          <>
            <label style={{ display: "block", marginBottom: 12 }}>
              <input type="checkbox" checked={whatsapp.enabled} onChange={(e) => saveWhatsApp({ enabled: e.target.checked })} />{" "}
              Send digests and reminders on WhatsApp
            </label>
            <p style={{ color: "#4b5565" }}>
              Access token: {whatsapp.token_present ? "saved in the OS keychain." : "not saved."}{" "}
              The token is stored by the Rust backend and handed to the sidecar when the app starts
              (restart after saving); this screen never shows it.
              In the demo the token field is disabled — link the channel in the desktop app.
            </p>
            <label style={{ display: "block", marginBottom: 12 }}>Access token (permanent System User token from Meta){" "}
              <input type="password" value={waToken} placeholder="EAAB…" autoComplete="off" disabled={!isTauri()}
                onChange={(e) => setWaToken(e.target.value)} />
              {" "}<button type="button" onClick={saveWhatsAppToken} disabled={!isTauri()}>Save token</button>
            </label>
            <label style={{ display: "block", marginBottom: 12 }}>Phone Number ID (numeric ID from WhatsApp &gt; API Setup — not the phone number){" "}
              <input value={whatsapp.phone_number_id} onChange={(e) => saveWhatsApp({ phone_number_id: e.target.value })} />
            </label>
            <label style={{ display: "block", marginBottom: 12 }}>Your WhatsApp number (international format, e.g. +2348012345678){" "}
              <input value={whatsapp.recipient} onChange={(e) => saveWhatsApp({ recipient: e.target.value })} />
            </label>
            <label style={{ display: "block", marginBottom: 12 }}>Digest template (Utility template you create in Meta&apos;s dashboard){" "}
              <input value={whatsapp.template_name} onChange={(e) => saveWhatsApp({ template_name: e.target.value })} />
            </label>
            <div style={{ marginBottom: 12 }}>
              Send on WhatsApp:{" "}
              <label><input type="checkbox" checked={whatsapp.notify_digest} onChange={(e) => saveWhatsApp({ notify_digest: e.target.checked })} /> Digests</label>{" "}
              <label><input type="checkbox" checked={whatsapp.notify_approvals} onChange={(e) => saveWhatsApp({ notify_approvals: e.target.checked })} /> Approvals waiting</label>{" "}
              <label><input type="checkbox" checked={whatsapp.notify_submission} onChange={(e) => saveWhatsApp({ notify_submission: e.target.checked })} /> Submissions</label>{" "}
              <label><input type="checkbox" checked={whatsapp.notify_new_role} onChange={(e) => saveWhatsApp({ notify_new_role: e.target.checked })} /> New matching roles</label>
            </div>
            {!whatsapp.ready && (
              <p role="alert" style={{ background: "#fef3c7", border: "1px solid #f59e0b", borderRadius: 8, padding: 12 }}>
                Not ready yet: {whatsapp.missing.join("; ")}
              </p>
            )}
            <p>
              <button type="button" onClick={linkWhatsApp}>Link — send test message</button>{" "}
              <button type="button" onClick={async () => {
                try {
                  const r = await api.sendWhatsAppDigest();
                  setNotice(`WhatsApp digest sent (message ${r.message_id ?? "unknown"}).`);
                } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
              }}>Send test digest</button>
            </p>
            <p style={{ color: "#4b5565" }}>
              Digests go out as your approved Utility template — never as free-form text, because Meta only
              allows free-form messages inside the 24-hour window after you message the business, and this
              app has no way to know whether that window is open. Meta charges per delivered template
              message (Nigeria utility: $0.0067 — about $1 a month at 5 digests a day).
            </p>
            <details>
              <summary style={{ cursor: "pointer" }}>How do I set up WhatsApp? (?)</summary>
              <pre style={{ whiteSpace: "pre-wrap", fontSize: 13 }}>{whatsapp.setup_guide}</pre>
            </details>
          </>
        )}
      </section>

      <section className="card" style={{ marginBottom: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>
          Telegram{" "}
          <button type="button" aria-label="How to set up a Telegram bot"
            onClick={() => setShowTelegramGuide((v) => !v)}
            style={{ border: "1px solid #9ca3af", borderRadius: "50%", width: 22, height: 22, cursor: "pointer", background: "#fff" }}>
            ?
          </button>
        </h2>
        {showTelegramGuide && (
          <div role="note" style={{ background: "#f9fafb", border: "1px solid #e5e7eb", borderRadius: 8, padding: 12, marginBottom: 12 }}>
            <p style={{ marginTop: 0 }}><strong>Set up your own Telegram bot — step by step.</strong> You create the bot; HireMeOrElse only talks to it. It takes about two minutes and costs nothing.</p>
            <ol style={{ paddingLeft: 20, marginBottom: 0 }}>
              {TELEGRAM_GUIDE_STEPS.map((step, i) => <li key={i} style={{ marginBottom: 6 }}>{step}</li>)}
            </ol>
          </div>
        )}
        <p style={{ color: "#4b5565" }}>
          Status: {telegram ? (telegram.linked ? "linked." : telegram.token_present ? "bot token saved, chat not linked yet." : "not linked.") : "loading…"}
          {" "}Your bot token is stored in the OS keychain on this computer only — it is never shown here, never saved in a file, and never sent anywhere except to Telegram when you link.
          Telegram is its own opt-in: turning it on never turns on email or desktop notifications.
        </p>
        <label style={{ display: "block", marginBottom: 12 }}>Bot token (from @BotFather){" "}
          <input type="password" value={botToken} placeholder="123456789:AAE…" autoComplete="off"
            onChange={(e) => setBotToken(e.target.value)} />
        </label>
        <label style={{ display: "block", marginBottom: 12 }}>Chat ID{" "}
          <input value={chatId} placeholder="e.g. 123456789" onChange={(e) => setChatId(e.target.value)} />
        </label>
        {telegramChats.length > 0 && (
          <p style={{ marginBottom: 12 }}>Found chats:{" "}
            {telegramChats.map((c) => (
              <button key={c.chat_id} type="button" onClick={() => setChatId(c.chat_id)}
                style={{ marginRight: 8, cursor: "pointer" }}>
                {c.title || c.chat_id} ({c.chat_id})
              </button>
            ))}
          </p>
        )}
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          <button type="button" onClick={linkTelegram} disabled={!botToken.trim() || !chatId.trim()}>Link</button>
          <button type="button" onClick={findTelegramChats} disabled={!telegram?.linked && !telegram?.token_present}>Find my chat</button>
          <button type="button" onClick={testTelegram} disabled={!telegram?.linked}>Send test message</button>
          <button type="button" onClick={unlinkTelegram} disabled={!telegram?.linked && !telegram?.token_present}>Unlink</button>
        </div>
        {telegram && (
          <>
            <label style={{ display: "block", marginBottom: 8 }}>
              <input type="checkbox" checked={telegram.enabled} onChange={(e) => saveTelegram({ enabled: e.target.checked })} />{" "}
              Telegram messages on
            </label>
            <label style={{ display: "block", marginBottom: 8 }}>
              <input type="checkbox" checked={telegram.send_digest} onChange={(e) => saveTelegram({ send_digest: e.target.checked })} />{" "}
              Digests
            </label>
            <label style={{ display: "block", marginBottom: 8 }}>
              <input type="checkbox" checked={telegram.send_approvals} onChange={(e) => saveTelegram({ send_approvals: e.target.checked })} />{" "}
              Approvals waiting
            </label>
            <label style={{ display: "block", marginBottom: 8 }}>
              <input type="checkbox" checked={telegram.send_submissions} onChange={(e) => saveTelegram({ send_submissions: e.target.checked })} />{" "}
              Application submitted
            </label>
            <label style={{ display: "block" }}>
              <input type="checkbox" checked={telegram.send_new_roles} onChange={(e) => saveTelegram({ send_new_roles: e.target.checked })} />{" "}
              New high-fit roles
            </label>
          </>
        )}
      </section>

      <section className="card">
        <h2 style={{ fontSize: 15, marginBottom: 12 }}>Submission behaviour</h2>
        <label style={{ display: "block" }}>Autonomy level{" "}
          <select value={settings.autonomy_level} onChange={(e) => save({ autonomy_level: e.target.value as Settings["autonomy_level"] })}>
            <option value="L1">L1 — approve each (default)</option>
            <option value="L2">L2 — auto-apply above a score on supported ATSs</option>
            <option value="L3">L3 — full autopilot up to the daily cap</option>
          </select>
        </label>
        <p style={{ color: "#4b5565" }}>
          L2/L3 unlock only after Phase 3 proves Tier A reliability. Tiers: A Greenhouse/Lever clean submit;
          B Ashby conditional (handoff first); C Workable handoff only; email via SMTP from day one.
          Never more than 5 submissions per hour per source domain; never retry a CAPTCHA failure.
        </p>
      </section>
    </div>
  );
}
