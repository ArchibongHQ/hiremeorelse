import { useEffect, useMemo, useState } from "react";
import { createApi, type ApiClient } from "./lib/api";
import { startNotificationPoller } from "./lib/notifications";
import ApprovalsPage from "./pages/Approvals";
import DashboardPage from "./pages/Dashboard";
import SettingsPage from "./pages/Settings";
import SourcesPage from "./pages/Sources";
import TrackerPage from "./pages/Tracker";

export type Page = "dashboard" | "approvals" | "tracker" | "sources" | "settings";

const NAV: { id: Page; label: string }[] = [
  { id: "dashboard", label: "Dashboard" },
  { id: "approvals", label: "Approvals" },
  { id: "tracker", label: "Tracker" },
  { id: "sources", label: "Sources" },
  { id: "settings", label: "Settings" },
];

export default function App() {
  const [page, setPage] = useState<Page>("dashboard");
  // One client for the session. Sidecar by default; mock only with
  // explicit VITE_HME_API=mock (dev/demo — see lib/api.ts).
  const api: ApiClient = useMemo(() => createApi(), []);
  const isMock = import.meta.env.VITE_HME_API === "mock";
  // Native desktop notifications: poll the sidecar for due reminders
  // while the app is open (every 60s). In demo mode the mock adapter
  // reports nothing due, so the poller is a no-op there.
  useEffect(() => startNotificationPoller(api), [api]);

  return (
    <div className="app-shell">
      <nav aria-label="Main" className="app-nav">
        <div style={{ fontSize: 18, fontWeight: 600, padding: "0 12px 16px" }}>HireMeOrElse</div>
        {NAV.map((item) => (
          <button
            key={item.id}
            onClick={() => setPage(item.id)}
            aria-current={page === item.id ? "page" : undefined}
            style={{
              textAlign: "left", background: page === item.id ? "#1a2233" : "transparent",
              color: page === item.id ? "#ffffff" : "#a3a9b8",
              border: "none", borderRadius: 8, padding: "10px 12px", cursor: "pointer",
              borderLeft: page === item.id ? "3px solid #ffb800" : "3px solid transparent",
            }}
          >
            {item.label}
          </button>
        ))}
        <div style={{ marginTop: "auto", fontSize: 12, color: "#7a8296", padding: "12px" }}>
          {isMock ? "Demo data — no real jobs, no submissions." : "Connected to the local sidecar."}
          <br />100/day is a ceiling, not a quota.
        </div>
      </nav>
      <main className="app-main">
        {page === "dashboard" && <DashboardPage api={api} goToApprovals={() => setPage("approvals")} />}
        {page === "approvals" && <ApprovalsPage api={api} />}
        {page === "tracker" && <TrackerPage api={api} />}
        {page === "sources" && <SourcesPage api={api} />}
        {page === "settings" && <SettingsPage api={api} />}
      </main>
    </div>
  );
}
