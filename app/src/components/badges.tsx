import type { Status } from "../lib/types";

/** Status pill: colour + text label, never colour alone (Design Taste §6). */
export function StatusPill({ status }: { status: Status | string }) {
  const cls =
    status === "Submitted" || status === "Offer" || status === "Interview"
      ? "pill-good"
      : status === "Rejected" || status === "Withdrawn"
        ? "pill-bad"
        : status === "Awaiting Approval"
          ? "pill-warn"
          : status === "Manual Submission Required"
            ? "pill-warn"
            : "pill-neutral";
  return <span className={`pill ${cls}`}>{status}</span>;
}

export function FitScore({ score }: { score: number | null }) {
  if (score === null) return <span style={{ color: "#6b7487" }}>—</span>;
  const band = score >= 90 ? "excellent" : score >= 76 ? "strong" : score >= 60 ? "plausible" : score >= 40 ? "weak" : "wrong field";
  return (
    <span>
      <strong style={{ fontVariantNumeric: "tabular-nums" }}>{score}</strong>{" "}
      <span style={{ color: "#4b5565", fontSize: 12 }}>{band}</span>
    </span>
  );
}

export function VerificationBadge({ passed, reason }: { passed: boolean; reason: string | null }) {
  return passed ? (
    <span className="pill pill-good">PDF verified for ATS text extraction</span>
  ) : (
    <span className="pill pill-bad">Verification failed: {reason ?? "unknown reason"}</span>
  );
}
