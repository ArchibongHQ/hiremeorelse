import { useEffect, useState } from "react";
import type { ApiClient } from "../lib/api";
import type { DashboardSummary } from "../lib/types";

/** Dashboard (PRD §13): pending approvals, applications this week,
    response rate, fit-score distribution. No hero, no marketing copy —
    the opening is the live content (Operate mode). */
export default function DashboardPage({ api, goToApprovals }: { api: ApiClient; goToApprovals: () => void }) {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getSummary().then(setSummary).catch((e: Error) => setError(e.message));
  }, [api]);

  if (error) return <p role="alert">Could not load the dashboard: {error}</p>;
  if (!summary) return <p>Loading…</p>;

  const max = Math.max(1, ...summary.fit_distribution.map((d) => d.count));

  return (
    <div className="fade-in">
      <h1 style={{ fontSize: 28, marginBottom: 8 }}>Dashboard</h1>
      <p style={{ color: "#4b5565", marginTop: 0 }}>
        Success is measured at {summary.weekly_measure.low}–{summary.weekly_measure.high} submitted per week.
        100 per day is a ceiling, not a quota.
      </p>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 16 }}>
        <section className="card">
          <h2 style={{ fontSize: 13, color: "#4b5565" }}>Pending approvals</h2>
          <p style={{ fontSize: 32, margin: "8px 0", fontVariantNumeric: "tabular-nums" }}>{summary.pending_approvals}</p>
          <button className="btn-secondary" onClick={goToApprovals}>Review the queue</button>
        </section>
        <section className="card">
          <h2 style={{ fontSize: 13, color: "#4b5565" }}>Applications this week</h2>
          <p style={{ fontSize: 32, margin: "8px 0", fontVariantNumeric: "tabular-nums" }}>{summary.applications_this_week}</p>
          <p style={{ margin: 0, color: "#4b5565", fontSize: 13 }}>Target: {summary.weekly_measure.low}–{summary.weekly_measure.high} per week</p>
        </section>
        <section className="card">
          <h2 style={{ fontSize: 13, color: "#4b5565" }}>Response rate</h2>
          <p style={{ fontSize: 32, margin: "8px 0", fontVariantNumeric: "tabular-nums" }}>
            {summary.response_rate === null ? "—" : `${Math.round(summary.response_rate * 100)}%`}
          </p>
          <p style={{ margin: 0, color: "#4b5565", fontSize: 13 }}>
            {summary.response_rate === null ? "No responses recorded yet." : "Applied → response → interview → offer."}
          </p>
        </section>
      </div>
      <section className="card" style={{ marginTop: 16 }}>
        <h2 style={{ fontSize: 15, marginBottom: 16 }}>Fit-score distribution</h2>
        {summary.fit_distribution.map((d) => (
          <div key={d.band} style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 8 }}>
            <span style={{ width: 160, fontSize: 13 }}>{d.band}</span>
            <div style={{ flex: 1, background: "#eceff4", borderRadius: 4, height: 16 }}>
              <div style={{ width: `${(d.count / max) * 100}%`, background: "#ffb800", height: "100%", borderRadius: 4 }} />
            </div>
            <span style={{ width: 32, textAlign: "right", fontVariantNumeric: "tabular-nums" }}>{d.count}</span>
          </div>
        ))}
        <p style={{ color: "#4b5565", fontSize: 13, marginBottom: 0 }}>
          Tailor bar 76, show bar 45. Bands: 90–100 excellent, 76–89 strong, 60–75 plausible, 40–59 weak, 0–39 wrong field.
        </p>
      </section>
    </div>
  );
}
