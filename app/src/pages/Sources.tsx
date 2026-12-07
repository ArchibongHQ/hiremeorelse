import { useEffect, useState } from "react";
import type { ApiClient } from "../lib/api";
import type { SourceHealth } from "../lib/types";

/** Sources (PRD §13): toggle adapters on/off, view adapter health.
    HiringCafe is a manual link-out only — it can never be enabled as a
    crawl source. Nigerian boards are listed once their probe lands. */
export default function SourcesPage({ api }: { api: ApiClient }) {
  const [sources, setSources] = useState<SourceHealth[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.getSources().then(setSources).catch((e: Error) => setError(e.message));
  }, [api]);

  if (error) return <p role="alert">Could not load sources: {error}</p>;

  return (
    <div className="fade-in">
      <h1 style={{ fontSize: 28, marginBottom: 8 }}>Sources</h1>
      <p style={{ color: "#4b5565", marginTop: 0 }}>
        Tier A official ATS feeds first, Tier B RSS/keyed feeds second. JSearch is the only route to
        LinkedIn/Indeed/Glassdoor listings. Discovery runs every 6 hours per source.
        An adapter is marked degraded after repeated failures.
      </p>
      <div className="card">
        <table>
          <thead><tr><th>Adapter</th><th>Tier</th><th>Status</th><th>Last run</th><th>Leads today</th><th>Enabled</th></tr></thead>
          <tbody>
            {sources.map((s) => (
              <tr key={s.name}>
                <td>{s.name}</td>
                <td>{s.tier === "link-out" ? "Manual link-out" : `Tier ${s.tier}`}</td>
                <td>
                  <span className={`pill ${s.status === "healthy" ? "pill-good" : s.status === "degraded" ? "pill-warn" : "pill-bad"}`}>
                    {s.status}
                  </span>
                  {s.failure_count > 0 && <span style={{ color: "#4b5565", fontSize: 12 }}> ({s.failure_count} failures)</span>}
                </td>
                <td>{s.last_run ?? "—"}</td>
                <td className="num">{s.leads_today}</td>
                <td>
                  {s.tier === "link-out" ? (
                    <span style={{ color: "#4b5565", fontSize: 13 }}>Link-out only — never a crawl source</span>
                  ) : (
                    <input
                      type="checkbox"
                      aria-label={`Enable ${s.name}`}
                      checked={s.enabled}
                      onChange={async (e) => {
                        await api.setSourceEnabled(s.name, e.target.checked);
                        setSources((ss) => ss.map((x) => (x.name === s.name ? { ...x, enabled: e.target.checked } : x)));
                      }}
                    />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p style={{ color: "#4b5565", fontSize: 13 }}>
        Nigerian boards (Jobberman, MyJobMag, Hot Nigerian Jobs) are in scope, pending a live probe.
        Until it lands, Nigeria coverage comes via JSearch / Google for Jobs, which indexes them.
      </p>
    </div>
  );
}
