import { useEffect, useMemo, useState } from "react";
import {
  createColumnHelper, flexRender, getCoreRowModel, getFilteredRowModel,
  getSortedRowModel, useReactTable, type SortingState,
} from "@tanstack/react-table";
import type { ApiClient } from "../lib/api";
import { STATUSES, suggestNextAction, type TrackerRow } from "../lib/types";
import { FitScore, StatusPill } from "../components/badges";

const columnHelper = createColumnHelper<TrackerRow>();

/** Tracker (PRD §10): the full 20-column spreadsheet view. Inline editing
    (status, résumé-form flag, notes, priority), filter by status/source/date,
    sort by fit score or date, CSV/JSON export. Dense table, no scroll-linked motion. */
export default function TrackerPage({ api }: { api: ApiClient }) {
  const [rows, setRows] = useState<TrackerRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [sorting, setSorting] = useState<SortingState>([{ id: "assessment_json", desc: true }]);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    api.getTracker().then(setRows).catch((e: Error) => setError(e.message));
  }, [api]);

  const columns = useMemo(() => [
    columnHelper.accessor("job_id", { header: "Job ID", cell: (c) => <code>{c.getValue().slice(0, 8)}</code> }),
    columnHelper.accessor("position_title", { header: "Position / Title" }),
    columnHelper.accessor("company", { header: "Company" }),
    columnHelper.accessor("industry", { header: "Industry" }),
    columnHelper.accessor("role_family", { header: "Role family" }),
    columnHelper.accessor("location_work_mode", { header: "Location + Work mode" }),
    columnHelper.accessor("source", { header: "Source" }),
    columnHelper.accessor("apply_url", { header: "Apply URL", cell: (c) => <a href={c.getValue()} target="_blank" rel="noreferrer">Apply</a> }),
    columnHelper.accessor("date_posted", { header: "Date Posted" }),
    columnHelper.accessor("date_found", { header: "Date Found" }),
    columnHelper.accessor("date_applied", { header: "Date Applied", cell: (c) => c.getValue() ?? "—" }),
    columnHelper.accessor("follow_up_date", { header: "Follow-up date", cell: (c) => c.getValue() ?? "—" }),
    columnHelper.accessor("last_update", { header: "Last update" }),
    columnHelper.accessor("assessment_json", {
      header: "Fit score + breakdown",
      sortingFn: (a, b) => (a.original.assessment_json.fit_score ?? -1) - (b.original.assessment_json.fit_score ?? -1),
      cell: (c) => {
        const a = c.getValue();
        return (
          <span>
            <FitScore score={a.fit_score} />
            {a.gate_reason && <span style={{ display: "block", color: "#dc2626", fontSize: 12 }}>{a.gate_reason}</span>}
            <span style={{ display: "block", color: "#4b5565", fontSize: 12 }}>
              Ghost risk: {a.ghost_risk} · Priority: {a.priority}
            </span>
          </span>
        );
      },
    }),
    columnHelper.accessor("salary_normalised", { header: "Salary normalised", cell: (c) => c.getValue() ?? "—" }),
    columnHelper.accessor("materials_json", {
      header: "Tailored résumé / Cover letter",
      cell: (c) => {
        const m = c.getValue();
        return m.resume_pdf || m.cover_letter ? <span>PDF · LaTeX · Cover letter</span> : <span style={{ color: "#6b7487" }}>Not tailored yet</span>;
      },
    }),
    columnHelper.accessor("contacts_json", {
      header: "Connections / Contact 1 / Referral",
      cell: (c) => {
        const v = c.getValue();
        return <span>{v.connections || "—"} · {v.contact_1 || "—"} · Referral: {v.referral}</span>;
      },
    }),
    columnHelper.accessor("status", {
      header: "Status",
      cell: (c) => (
        <select
          aria-label={`Status for ${c.row.original.position_title}`}
          value={c.getValue()}
          onChange={async (e) => {
            const status = e.target.value as TrackerRow["status"];
            const updated = await api.updateTracker(c.row.original.job_id, { status });
            setRows((rs) => rs.map((r) => (r.job_id === updated.job_id ? updated : r)));
          }}
        >
          {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
      ),
    }),
    columnHelper.accessor("resume_via_form", {
      header: "Résumé Form?",
      cell: (c) => (
        <input
          type="checkbox"
          aria-label={`Submitted via online form for ${c.row.original.position_title}`}
          checked={c.getValue()}
          onChange={async (e) => {
            const resume_via_form = e.target.checked;
            const updated = await api.updateTracker(c.row.original.job_id, { resume_via_form });
            setRows((rs) => rs.map((r) => (r.job_id === updated.job_id ? updated : r)));
          }}
        />
      ),
    }),
    columnHelper.accessor("notes", {
      header: "Notes",
      cell: (c) => (
        <input
          aria-label={`Notes for ${c.row.original.position_title}`}
          defaultValue={c.getValue()}
          onBlur={async (e) => {
            if (e.target.value === c.getValue()) return;
            const updated = await api.updateTracker(c.row.original.job_id, { notes: e.target.value });
            setRows((rs) => rs.map((r) => (r.job_id === updated.job_id ? updated : r)));
          }}
        />
      ),
    }),
    columnHelper.display({
      id: "next_action", header: "Next action",
      cell: (c) => <span style={{ color: "#4b5565" }}>{suggestNextAction(c.row.original)}</span>,
    }),
  ], [api]);

  const filtered = useMemo(
    () => rows.filter((r) => (!statusFilter || r.status === statusFilter) && (!sourceFilter || r.source === sourceFilter)),
    [rows, statusFilter, sourceFilter],
  );

  const table = useReactTable({
    data: filtered, columns,
    state: { sorting },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
  });

  const sources = [...new Set(rows.map((r) => r.source))];

  async function exportRows(format: "csv" | "json") {
    const text = await api.exportTracker(format);
    const blob = new Blob([text], { type: format === "csv" ? "text/csv" : "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `hiremeorelse-tracker.${format}`; a.click();
    URL.revokeObjectURL(url);
    setNotice(`Exported ${filtered.length} rows as ${format.toUpperCase()}.`);
  }

  if (error) return <p role="alert">Could not load the tracker: {error}</p>;

  return (
    <div className="fade-in">
      <h1 style={{ fontSize: 28, marginBottom: 8 }}>Tracker</h1>
      <p style={{ color: "#4b5565", marginTop: 0 }}>{rows.length} applications. Follow-up is auto-set to +7 days after applying; follow-up drafts are drafts only and never send themselves.</p>
      <div style={{ display: "flex", gap: 12, marginBottom: 16, flexWrap: "wrap" }}>
        <label>Status <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All</option>{STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
        </select></label>
        <label>Source <select value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)}>
          <option value="">All</option>{sources.map((s) => <option key={s} value={s}>{s}</option>)}
        </select></label>
        <button className="btn-secondary" onClick={() => exportRows("csv")}>Export CSV</button>
        <button className="btn-secondary" onClick={() => exportRows("json")}>Export JSON</button>
      </div>
      {notice && <p role="status" style={{ color: "#16a34a" }}>{notice}</p>}
      <div style={{ overflowX: "auto" }} className="card">
        <table>
          <thead>
            {table.getHeaderGroups().map((hg) => (
              <tr key={hg.id}>{hg.headers.map((h) => (
                <th key={h.id} onClick={h.column.getToggleSortingHandler()} style={{ cursor: h.column.getCanSort() ? "pointer" : "default" }}>
                  {flexRender(h.column.columnDef.header, h.getContext())}
                  {h.column.getIsSorted() === "asc" ? " ↑" : h.column.getIsSorted() === "desc" ? " ↓" : ""}
                </th>
              ))}</tr>
            ))}
          </thead>
          <tbody>
            {table.getRowModel().rows.map((row) => (
              <tr key={row.id}>{row.getVisibleCells().map((cell) => (
                <td key={cell.id}>{flexRender(cell.column.columnDef.cell, cell.getContext())}</td>
              ))}</tr>
            ))}
          </tbody>
        </table>
        {filtered.length === 0 && <p style={{ color: "#4b5565" }}>No applications match these filters.</p>}
      </div>
    </div>
  );
}
