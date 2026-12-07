import { useEffect, useState } from "react";
import type { ApiClient } from "../lib/api";
import type { ApprovalCardData } from "../lib/types";
import { FitScore, VerificationBadge } from "../components/badges";

/** Approval queue (PRD §8): one card per application — job summary,
    side-by-side diff, cover letter preview, fit breakdown, verification
    badge, cost per application. Approve / Edit / Reject. Batch approval
    only after diffs have been viewed (enforced by the API and by P3). */
export default function ApprovalsPage({ api }: { api: ApiClient }) {
  const [cards, setCards] = useState<ApprovalCardData[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  useEffect(() => {
    api.getApprovals().then(setCards).catch((e: Error) => setError(e.message));
  }, [api]);

  const pending = cards.filter((c) => c.status === "pending");

  async function refresh() {
    setCards(await api.getApprovals());
  }

  async function viewDiff(card: ApprovalCardData) {
    if (!card.diff_viewed) {
      await api.markDiffViewed(card.id);
      setCards((cs) => cs.map((c) => (c.id === card.id ? { ...c, diff_viewed: true } : c)));
    }
  }

  async function batchApprove() {
    const ids = [...selected];
    const result = await api.batchApprove(ids);
    setNotice(
      result.approved.length > 0
        ? `Approved ${result.approved.length} application(s).${Object.entries(result.blocked).length ? ` Blocked: ${Object.entries(result.blocked).map(([id, why]) => `${id.slice(0, 8)} (${why})`).join(", ")}.` : ""}`
        : "Nothing approved — every selected card was blocked. Review its diff first.",
    );
    setSelected(new Set());
    await refresh();
  }

  if (error) return <p role="alert">Could not load the approval queue: {error}</p>;

  return (
    <div className="fade-in">
      <h1 style={{ fontSize: 28, marginBottom: 8 }}>Approvals</h1>
      <p style={{ color: "#4b5565", marginTop: 0 }}>
        {pending.length} application(s) awaiting review. Nothing is submitted without your approval.
        Batch approval works only for cards whose diff you have opened.
      </p>
      {notice && <p role="status" style={{ color: "#16a34a" }}>{notice}</p>}
      {selected.size > 0 && (
        <button className="btn-primary" onClick={batchApprove} style={{ marginBottom: 16 }}>
          Approve {selected.size} selected
        </button>
      )}
      {pending.length === 0 && <p>No applications are awaiting approval.</p>}
      {pending.map((card) => (
        <article key={card.id} className="card" style={{ marginBottom: 16 }}>
          <div style={{ display: "flex", gap: 12, alignItems: "baseline", flexWrap: "wrap" }}>
            <h2 style={{ fontSize: 18 }}>{card.lead.title}</h2>
            <span style={{ color: "#4b5565" }}>{card.lead.company} · {card.lead.location} ({card.lead.work_mode})</span>
          </div>
          <p style={{ color: "#4b5565" }}>
            Source: {card.lead.source} · <a href={card.lead.apply_url} target="_blank" rel="noreferrer">Apply URL</a> ·
            Posted {card.lead.date_posted} · Fit: <FitScore score={card.lead.fit_score} /> ·
            Cost: ${card.cost_usd.toFixed(3)} · Ghost risk: {card.lead.ghost_risk}
          </p>
          <p><VerificationBadge passed={card.verification.passed} reason={card.verification.reason} /></p>

          <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open) void viewDiff(card); }}>
            <summary style={{ cursor: "pointer", fontWeight: 500 }}>
              Side-by-side diff — master resume vs tailored resume {card.diff_viewed ? "(reviewed)" : "(not reviewed yet)"}
            </summary>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginTop: 12 }}>
              <div>
                <h3 style={{ fontSize: 13, color: "#4b5565" }}>Master resume (unchanged)</h3>
                <ul>{card.diff.unchanged.map((l) => <li key={l}>{l}</li>)}</ul>
                <h3 style={{ fontSize: 13, color: "#4b5565" }}>Removed by tailoring</h3>
                <ul>{card.diff.removed.map((l) => <li key={l} className="diff-remove">{l}</li>)}</ul>
              </div>
              <div>
                <h3 style={{ fontSize: 13, color: "#4b5565" }}>Added by tailoring</h3>
                <ul>{card.diff.added.map((l) => <li key={l} className="diff-add">{l}</li>)}</ul>
                {card.lead.fit_breakdown && (
                  <>
                    <h3 style={{ fontSize: 13, color: "#4b5565" }}>Fit breakdown</h3>
                    <ul>
                      <li>Role {card.lead.fit_breakdown.role}/15</li>
                      <li>Stack {card.lead.fit_breakdown.stack}/20</li>
                      <li>Proof {card.lead.fit_breakdown.proof}/18</li>
                      <li>Seniority {card.lead.fit_breakdown.seniority}/20</li>
                      <li>Logistics {card.lead.fit_breakdown.logistics}/12</li>
                      <li>Semantic {card.lead.fit_breakdown.semantic}/15</li>
                      {card.lead.fit_breakdown.penalties.map((p) => <li key={p.name}>{p.name}: {p.points}</li>)}
                    </ul>
                  </>
                )}
              </div>
            </div>
          </details>

          <details style={{ marginTop: 12 }}>
            <summary style={{ cursor: "pointer", fontWeight: 500 }}>Cover letter preview</summary>
            <p style={{ whiteSpace: "pre-wrap" }}>{card.cover_letter_preview}</p>
          </details>

          <div style={{ display: "flex", gap: 12, marginTop: 16, alignItems: "center", flexWrap: "wrap" }}>
            <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="checkbox"
                checked={selected.has(card.id)}
                onChange={(e) => {
                  const next = new Set(selected);
                  if (e.target.checked) next.add(card.id); else next.delete(card.id);
                  setSelected(next);
                }}
              />
              Select for batch approval
            </label>
            <button
              className="btn-primary"
              disabled={!card.verification.passed}
              onClick={async () => { await api.approve(card.id); await refresh(); setNotice("Approved. In the desktop app this submits the application; in demo mode nothing is sent."); }}
            >
              Approve → Submit
            </button>
            <button className="btn-secondary" onClick={() => setNotice("Edit opens the LaTeX editor. The edited draft is re-compiled and re-verified before it can be approved.")}>
              Edit (LaTeX)
            </button>
            <button
              className="btn-secondary"
              onClick={async () => {
                const reason = window.prompt("Rejection reason (optional):", "") ?? "";
                await api.reject(card.id, reason);
                await refresh();
              }}
            >
              Reject
            </button>
            {!card.verification.passed && <span style={{ color: "#dc2626", fontSize: 13 }}>Approval is blocked until the PDF passes verification.</span>}
          </div>
        </article>
      ))}
    </div>
  );
}
