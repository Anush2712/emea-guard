import { useMemo, useState } from "react";
import { Chart, SEV_COLOR } from "../components/Chart";
import { GroupSwitch, GROUP_LABEL } from "../components/tech";
import { Card, DataTable, Drawer, ErrorBox, fmtDate, Kpi, Loading, PageHead, Sev, Status, uniq, useApi } from "../components/ui";
import { SEVERITIES, type AuditIssue, type Group } from "../types";

function DueCell({ i }: { i: AuditIssue }) {
  return (
    <span style={{ whiteSpace: "nowrap", color: i.past_due ? "#a3191a" : undefined }}>
      {fmtDate(i.effective_due)}{i.past_due ? " · past due" : ""}
      {i.revised_due && (
        <div className="faint">{i.extension_approved ? `extended from ${fmtDate(i.original_due)}` : `extension to ${fmtDate(i.revised_due)} not approved`}</div>
      )}
    </span>
  );
}

export default function TechAuditIssues() {
  const { data, error } = useApi<AuditIssue[]>("/api/tech/audit-issues");
  const [group, setGroup] = useState<Group | "ALL">("ALL");
  const [status, setStatus] = useState("open");
  const [source, setSource] = useState("");
  const [rating, setRating] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<AuditIssue | null>(null);
  const scoped = useMemo(() => (data ?? []).filter((i) => group === "ALL" || i.governance_group === group), [data, group]);
  const rows = useMemo(() => scoped.filter((i) => (status === "open" ? !i.closed_at : status === "past" ? i.past_due : !status || i.status === status) &&
    (!source || i.source === source) && (!rating || i.rating === rating) &&
    (!q || `${i.issue_ref} ${i.title} ${i.owner ?? ""}`.toLowerCase().includes(q.toLowerCase()))), [scoped, status, source, rating, q]);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading what="audit issues" />;
  const openIssues = scoped.filter((i) => !i.closed_at);
  const sources = uniq(data.map((i) => i.source));

  return (
    <>
      <PageHead title="Audit and regulatory issues"
        desc="Technology issues raised by Internal Audit, the external auditors and the supervisors, or self-identified: due dates, extensions, remediation actions and Internal Audit validation."
        actions={<GroupSwitch value={group} onChange={setGroup} all />} />
      <div className="grid g6">
        <Kpi label="Open issues" value={openIssues.length} hint={`${scoped.length} raised since mid-2025`} />
        <Kpi label="Past due" value={openIssues.filter((i) => i.past_due).length} hint="No approved extension" />
        <Kpi label="Pending validation" value={openIssues.filter((i) => i.status === "Pending Validation").length} hint="Awaiting Internal Audit" />
        <Kpi label="Critical or High open" value={openIssues.filter((i) => i.rating === "Critical" || i.rating === "High").length} />
        <Kpi label="Closed and validated" value={scoped.filter((i) => i.closed_at && i.validated_by_audit).length} />
        <Kpi label="Closed, not validated" value={scoped.filter((i) => i.closed_at && !i.validated_by_audit).length} hint="Flagged by record check RC-17" />
      </div>
      <div className="grid split split-320 mt">
        <Card title="Issues">
          <div className="filters">
            <input type="search" placeholder="Search issues, owners…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search issues" />
            <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
              <option value="open">Open (not closed)</option><option value="past">Past due</option><option value="">All statuses</option>
              {["In Progress", "Pending Validation", "Closed"].map((s) => <option key={s}>{s}</option>)}
            </select>
            <select value={source} onChange={(e) => setSource(e.target.value)} aria-label="Source"><option value="">All sources</option>{sources.map((s) => <option key={s}>{s}</option>)}</select>
            <select value={rating} onChange={(e) => setRating(e.target.value)} aria-label="Rating"><option value="">All ratings</option>{SEVERITIES.map((s) => <option key={s}>{s}</option>)}</select>
          </div>
          <DataTable<AuditIssue> rows={rows} onRow={setOpen} selectedId={open?.id} empty="No issues match these filters." cols={[
            { key: "issue_ref", label: "Issue", render: (i) => <><span className="mono">{i.issue_ref}</span><div className="faint">{i.source}</div></> },
            { key: "title", label: "Finding", render: (i) => <div className="cell-wide">{i.title}<div className="faint">{i.legal_entity}, owner {i.owner}</div></div> },
            { key: "rating", label: "Rating", render: (i) => <Sev s={i.rating} />, sort: (i) => SEVERITIES.length - SEVERITIES.indexOf(i.rating) },
            { key: "effective_due", label: "Due", render: (i) => <DueCell i={i} /> },
            { key: "status", label: "Status", render: (i) => (
              <span className="row" style={{ gap: 4 }}><Status s={i.status} />{i.closed_at && !i.validated_by_audit && <span className="badge b-bad">▲ Not validated</span>}</span>) },
            { key: "actions", label: "Actions", num: true, sort: (i) => i.actions.length, render: (i) => (
              <span>{i.actions.filter((a) => a.status !== "Closed").length}/{i.actions.length}{i.actions.some((a) => a.overdue) && <div className="faint" style={{ color: "#a3191a" }}>overdue</div>}</span>) },
          ]} />
        </Card>
        <Card title="Open issues by source and rating">
          <Chart height={260} label={`Open issues by source and rating: ${sources.map((src) => `${src} ${openIssues.filter((i) => i.source === src).length}`).join(", ")}`} data={SEVERITIES.map((s) => ({
            type: "bar" as const, orientation: "h" as const, name: s, y: sources, marker: { color: SEV_COLOR[s] },
            x: sources.map((src) => openIssues.filter((i) => i.source === src && i.rating === s).length),
            hovertemplate: `%{y}: %{x} ${s}<extra></extra>`,
          }))} layout={{ barmode: "stack", showlegend: true, legend: { orientation: "h", y: -0.2 }, margin: { l: 120, r: 10, t: 4, b: 50 } }} />
          <div className="faint">Issues close only after Internal Audit validates the remediation evidence.</div>
        </Card>
      </div>

      {open && (
        <Drawer title={`${open.issue_ref} · ${open.title}`} sub={`${GROUP_LABEL[open.governance_group]} · ${open.legal_entity} · ${open.source}`} onClose={() => setOpen(null)}>
          <div className="row" style={{ marginBottom: 12 }}>
            <Sev s={open.rating} /><Status s={open.status} />
            {open.past_due && <span className="badge b-bad">▲ Past due</span>}
            {open.closed_at && !open.validated_by_audit && <span className="badge b-bad">▲ Closed without validation</span>}
          </div>
          <dl className="kv">
            <dt>Finding</dt><dd>{open.description}</dd>
            <dt>Owner</dt><dd>{open.owner}</dd>
            <dt>Raised</dt><dd>{fmtDate(open.raised_date)}</dd>
            <dt>Agreed due date</dt><dd>{fmtDate(open.original_due)}</dd>
            {open.revised_due && <><dt>Revised due date</dt><dd>{fmtDate(open.revised_due)} {open.extension_approved ? <span className="badge b-good">✓ Extension approved</span> : <span className="badge b-bad">▲ Not approved</span>}</dd></>}
            <dt>Effective due</dt><dd>{fmtDate(open.effective_due)}{open.days_to_due !== null ? ` (${open.days_to_due >= 0 ? `${open.days_to_due} days left` : `${-open.days_to_due} days past`})` : ""}</dd>
            {open.closed_at && <><dt>Closed</dt><dd>{fmtDate(open.closed_at)}</dd></>}
            <dt>Validated by Internal Audit</dt><dd>{open.validated_by_audit ? `Yes, ${fmtDate(open.validated_at)}` : "No"}</dd>
          </dl>
          <h3 className="mt" style={{ marginBottom: 8 }}>Remediation actions ({open.actions.length})</h3>
          <div className="table-wrap" style={{ maxHeight: "none" }}>
            <table>
              <thead><tr><th>Action</th><th>Owner</th><th>Due</th><th>Status</th></tr></thead>
              <tbody>{open.actions.map((a) => (
                <tr key={a.action_ref}>
                  <td><span className="mono">{a.action_ref}</span><div>{a.title}</div></td>
                  <td>{a.owner ?? "—"}</td>
                  <td style={{ whiteSpace: "nowrap", color: a.overdue ? "#a3191a" : undefined }}>{fmtDate(a.due_date)}{a.overdue ? " · overdue" : ""}</td>
                  <td><Status s={a.status} /></td>
                </tr>))}
              </tbody>
            </table>
          </div>
          <div className="faint" style={{ marginTop: 6 }}>Update these actions in the action log; overdue audit actions escalate to the {open.governance_group === "IE" ? "Board Audit Committee" : "SE Management Board"}.</div>
        </Drawer>
      )}
    </>
  );
}
