import { useMemo, useState, type FormEvent } from "react";
import { api, getSession } from "../api";
import { GroupSwitch, GROUP_LABEL } from "../components/tech";
import { Card, DataTable, Drawer, ErrorBox, fmtDate, Kpi, Loading, PageHead, Sev, Status, toast, useApi } from "../components/ui";
import type { GovAction, Group, HistoryEntry, MeetingRow, Stakeholder } from "../types";

const SOURCES = ["Forum", "Audit", "Resilience", "Record Check", "Strategy"];

function sourceRef(a: GovAction) {
  return a.meeting_ref ?? a.audit_issue_ref ?? a.resilience_test_ref ?? a.record_check_code ?? "";
}

function describe(h: HistoryEntry, people: Map<number, string>) {
  const who = (v: unknown) => (typeof v === "number" ? people.get(v) ?? `#${v}` : v ?? "none");
  switch (h.change) {
    case "created": return "Raised";
    case "due_date": return `Due date ${h.from ?? "—"} → ${h.to}`;
    case "owner": return `Owner ${who(h.from)} → ${who(h.to)}`;
    case "status": return `Status ${h.from} → ${h.to}`;
    case "escalated": return `Escalated to ${h.to}`;
    case "rebaseline": return "Re-baseline approved";
    case "evidence": return "Closure evidence added";
    default: return h.change;
  }
}

function today() { return new Date().toISOString().slice(0, 10); }

export default function TechActions() {
  const acts = useApi<GovAction[]>("/api/tech/actions");
  const people = useApi<Stakeholder[]>("/api/stakeholders");
  const meetings = useApi<MeetingRow[]>("/api/tech/meetings");
  const [group, setGroup] = useState<Group | "ALL">("ALL");
  const [source, setSource] = useState("");
  const [status, setStatus] = useState("open");
  const [flag, setFlag] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<GovAction | null>(null);
  const [raise, setRaise] = useState(false);
  const canWrite = getSession()?.role !== "auditor";

  const peopleById = useMemo(() => new Map((people.data ?? []).map((p) => [p.id, p.name])), [people.data]);
  const scoped = useMemo(() => (acts.data ?? []).filter((a) => group === "ALL" || a.governance_group === group), [acts.data, group]);
  const rows = useMemo(() => scoped.filter((a) =>
    (status === "open" ? a.status !== "Closed" : !status || a.status === status) && (!source || a.source === source) &&
    (!flag || (flag === "overdue" && a.overdue) || (flag === "escalation_due" && a.escalation_due) || (flag === "escalated" && !!a.escalated_at) ||
      (flag === "extended" && a.extension_count > 0) || (flag === "no_owner" && !a.owner_id)) &&
    (!q || `${a.action_ref} ${a.title} ${a.owner ?? ""} ${sourceRef(a)}`.toLowerCase().includes(q.toLowerCase()))), [scoped, status, source, flag, q]);

  const err = acts.error || people.error || meetings.error;
  if (err) return <ErrorBox error={err} />;
  if (!acts.data || !people.data || !meetings.data) return <Loading what="action log" />;
  const openActs = scoped.filter((a) => a.status !== "Closed");

  // A save that finishes after its drawer was closed updates the log but doesn't re-open the drawer.
  const saved = (a: GovAction, msg: string, show = false) => {
    acts.setData(acts.data!.some((x) => x.id === a.id) ? acts.data!.map((x) => (x.id === a.id ? a : x)) : [a, ...acts.data!]);
    setOpen((cur) => (show || cur?.id === a.id ? a : cur));
    toast(`${a.action_ref} ${msg}`);
  };

  return (
    <>
      <PageHead title="Action log"
        desc="Every action from forum meetings, audit issues, resilience tests and record checks. Closing needs evidence, a new due date needs a reason, and actions more than 30 days overdue go to the parent forum."
        actions={<>{canWrite && <button className="primary" onClick={() => setRaise(true)}>Raise action</button>}<GroupSwitch value={group} onChange={setGroup} all /></>} />
      <div className="grid g6">
        <Kpi label="Open" value={openActs.length} hint={`${scoped.length} actions in total`} />
        <Kpi label="Overdue" value={openActs.filter((a) => a.overdue).length} hint="Past the current due date" />
        <Kpi label="Escalation due" value={openActs.filter((a) => a.escalation_due).length} hint="Over 30 days overdue, not escalated" />
        <Kpi label="Escalated, open" value={openActs.filter((a) => a.escalated_at).length} hint="With the parent forum" />
        <Kpi label="Extended" value={openActs.filter((a) => a.extension_count > 0).length} hint="Open actions with a revised due date" />
        <Kpi label="Closed" value={scoped.filter((a) => a.status === "Closed").length} hint="Each with closure evidence" />
      </div>
      <Card className="mt" title="Actions">
        <div className="filters">
          <input type="search" placeholder="Search actions, owners, meetings…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search actions" />
          <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status"><option value="open">Open and in progress</option><option value="">All statuses</option>{["Open", "In Progress", "Closed"].map((s) => <option key={s}>{s}</option>)}</select>
          <select value={source} onChange={(e) => setSource(e.target.value)} aria-label="Source"><option value="">All sources</option>{SOURCES.map((s) => <option key={s}>{s}</option>)}</select>
          <select value={flag} onChange={(e) => setFlag(e.target.value)} aria-label="Flag">
            <option value="">Any flag</option><option value="overdue">Overdue</option><option value="escalation_due">Escalation due</option>
            <option value="escalated">Escalated</option><option value="extended">Extended</option><option value="no_owner">No owner</option>
          </select>
        </div>
        <DataTable<GovAction> rows={rows} onRow={setOpen} selectedId={open?.id} empty="No actions match these filters. Clear a filter to see more." cols={[
          { key: "action_ref", label: "Action", render: (a) => (
            <div className="cell-wide"><span className="mono faint">{a.action_ref}</span><div>{a.title}</div>
              <div className="show-sm-block faint">{a.priority} · {a.owner ?? "No owner"} · due {fmtDate(a.due_date)}{a.overdue ? `, ${a.days_overdue}d overdue` : ""}</div>
            </div>) },
          { key: "source", label: "Source", className: "hide-sm", render: (a) => <>{a.source}<div className="faint">{a.governance_group}{sourceRef(a) ? <>, <span className="mono">{sourceRef(a)}</span></> : null}</div></> },
          { key: "owner", label: "Owner", className: "hide-sm", render: (a) => (a.owner ? <>{a.owner}<div className="faint">{a.owner_title}</div></> : <span className="badge b-bad">▲ No owner</span>) },
          { key: "priority", label: "Priority", className: "hide-sm", render: (a) => <Sev s={a.priority} />, sort: (a) => ["Low", "Medium", "High", "Critical"].indexOf(a.priority) },
          { key: "due_date", label: "Due", className: "hide-sm", render: (a) => (
            <span style={{ whiteSpace: "nowrap", color: a.overdue ? "#a3191a" : undefined }}>
              {fmtDate(a.due_date)}{a.overdue ? ` · ${a.days_overdue}d overdue` : ""}
              {a.extension_count > 0 && <div className="faint">extended ×{a.extension_count}</div>}
            </span>) },
          { key: "status", label: "Status", render: (a) => (
            <span className="row" style={{ gap: 4 }}>
              <Status s={a.status} />
              {a.escalated_to && <span className="badge b-blue" title={`Escalated ${fmtDate(a.escalated_at)}`}>↑ {a.escalated_to}</span>}
              {a.escalation_due && <span className="badge b-bad">▲ Escalate</span>}
            </span>) },
        ]} />
      </Card>

      {open && <ActionDrawer key={open.id} a={open} people={people.data} peopleById={peopleById} canWrite={canWrite} onClose={() => setOpen(null)} onSaved={saved} />}
      {raise && <RaiseDrawer people={people.data} meetings={meetings.data} defaultGroup={group === "ALL" ? "SE" : group}
        onClose={() => setRaise(false)} onSaved={(a) => { setRaise(false); saved(a, "raised", true); }} />}
    </>
  );
}

function ActionDrawer({ a, people, peopleById, canWrite, onClose, onSaved }: {
  a: GovAction; people: Stakeholder[]; peopleById: Map<number, string>; canWrite: boolean; onClose: () => void; onSaved: (a: GovAction, msg: string) => void;
}) {
  const [evidence, setEvidence] = useState(a.closure_evidence ?? "");
  const [due, setDue] = useState(a.due_date ?? "");
  const [reason, setReason] = useState("");
  const [owner, setOwner] = useState<number | "">(a.owner_id ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const closed = a.status === "Closed";

  const send = async (body: Record<string, unknown>, msg: string) => {
    setBusy(true); setError(null);
    try { onSaved(await api.patch<GovAction>(`/api/tech/actions/${a.id}`, body), msg); setReason(""); }
    catch (e: any) { setError(e.message); toast(e.message, true); } finally { setBusy(false); }
  };

  return (
    <Drawer title={`${a.action_ref} · ${a.title}`} sub={`${GROUP_LABEL[a.governance_group]} · ${a.source}${sourceRef(a) ? ` · ${sourceRef(a)}` : ""} · raised ${fmtDate(a.raised_at)}`} onClose={onClose}>
      <div className="row" style={{ marginBottom: 12 }}>
        <Status s={a.status} /><Sev s={a.priority} />
        {a.overdue && <span className="badge b-bad">▲ {a.days_overdue} days overdue</span>}
        {a.escalated_to && <span className="badge b-blue">↑ Escalated to {a.escalated_to} on {fmtDate(a.escalated_at)}</span>}
        {a.escalation_due && <span className="badge b-bad">▲ Escalation due</span>}
        {!a.owner_id && <span className="badge b-bad">▲ No owner</span>}
      </div>
      <dl className="kv">
        {a.description && <><dt>Description</dt><dd>{a.description}</dd></>}
        <dt>Owner</dt><dd>{a.owner ?? "—"} <span className="faint">{a.owner_title}</span></dd>
        <dt>Due</dt><dd>{fmtDate(a.due_date)}{a.original_due_date && a.original_due_date !== a.due_date ? <span className="faint"> (originally {fmtDate(a.original_due_date)})</span> : null}</dd>
        <dt>Extensions</dt><dd>{a.extension_count}{a.extension_count > 2 ? " · needs a forum-approved re-baseline" : ""}</dd>
        {a.legal_entity && <><dt>Legal entity</dt><dd>{a.legal_entity}</dd></>}
        {closed && <><dt>Closed</dt><dd>{fmtDate(a.closed_at)}</dd><dt>Closure evidence</dt><dd>{a.closure_evidence || <span className="badge b-bad">▲ Missing</span>}</dd></>}
      </dl>

      {error && <div className="notice err mt">{error}</div>}
      {canWrite && (
        <div className="mt" style={{ display: "grid", gap: 12 }}>
          {!closed ? (
            <>
              <div className="card" style={{ padding: 12, display: "grid", gap: 8 }}>
                <h3>Close the action</h3>
                <label className="field">Closure evidence (required)<textarea rows={2} value={evidence} placeholder="e.g. Paper approved at SE-TF-2026-12; minutes reference D-…" onChange={(e) => setEvidence(e.target.value)} /></label>
                <div className="row">
                  <button className="primary" disabled={busy} onClick={() => send({ status: "Closed", closure_evidence: evidence }, "closed")}>Close action</button>
                  {a.status === "Open" && <button disabled={busy} onClick={() => send({ status: "In Progress" }, "in progress")}>Mark in progress</button>}
                </div>
              </div>
              <div className="card" style={{ padding: 12, display: "grid", gap: 8 }}>
                <h3>Due date and escalation</h3>
                <div className="grid g2" style={{ gap: 8 }}>
                  <label className="field">New due date<input type="date" value={due} min={today().slice(0, 4) + "-01-01"} onChange={(e) => setDue(e.target.value)} /></label>
                  <label className="field">Reason (needed to change the date or re-baseline)<input value={reason} placeholder="e.g. Vendor dependency, agreed at the forum" onChange={(e) => setReason(e.target.value)} /></label>
                </div>
                <div className="row">
                  <button disabled={busy || !due || due === a.due_date} onClick={() => send({ due_date: due, reason }, "due date changed")}>Change due date</button>
                  <button disabled={busy || !!a.escalated_at} onClick={() => send({ escalate: true, reason }, "escalated")}>{a.escalated_at ? "Already escalated" : "Escalate to parent forum"}</button>
                  <button disabled={busy} onClick={() => send({ rebaseline: true, reason }, "re-baseline recorded")}>Record re-baseline</button>
                </div>
              </div>
              <div className="card" style={{ padding: 12, display: "grid", gap: 8 }}>
                <h3>Reassign</h3>
                <div className="row" style={{ flexWrap: "nowrap" }}>
                  <select style={{ flex: 1 }} value={owner} onChange={(e) => setOwner(e.target.value ? Number(e.target.value) : "")} aria-label="New owner">
                    <option value="">Choose an owner…</option>
                    {[...people].sort((x, y) => x.name.localeCompare(y.name)).map((p) => <option key={p.id} value={p.id}>{p.name} · {p.title}</option>)}
                  </select>
                  <button disabled={busy || !owner || owner === a.owner_id} onClick={() => send({ owner_id: owner, reason }, "reassigned")}>Reassign</button>
                </div>
              </div>
            </>
          ) : (
            <div className="card" style={{ padding: 12, display: "grid", gap: 8 }}>
              <h3>Reopen</h3>
              <label className="field">Reason (required)<input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Internal Audit rejected the evidence" /></label>
              <div><button disabled={busy} onClick={() => send({ status: "Open", reason }, "reopened")}>Reopen action</button></div>
            </div>
          )}
        </div>
      )}

      <h3 className="mt" style={{ marginBottom: 8 }}>History</h3>
      <ol className="pipeline">
        {[...a.history].reverse().map((h, i) => (
          <li key={i}>
            <span className={`step-num ${h.change === "escalated" ? "bad" : ""}`}>{a.history.length - i}</span>
            <div>
              <div className="step-name">{describe(h, peopleById)} <span className="faint">· {fmtDate(h.date)}{h.by ? ` · ${h.by}` : ""}</span></div>
              {h.reason && <div className="step-detail">{h.reason}</div>}
            </div>
          </li>
        ))}
      </ol>
    </Drawer>
  );
}

function RaiseDrawer({ people, meetings, defaultGroup, onClose, onSaved }: {
  people: Stakeholder[]; meetings: MeetingRow[]; defaultGroup: Group; onClose: () => void; onSaved: (a: GovAction) => void;
}) {
  const [f, setF] = useState({ governance_group: defaultGroup as Group, title: "", description: "", owner_id: "", due_date: "", priority: "Medium", source: "Forum", meeting_id: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const groupMeetings = meetings.filter((m) => m.governance_group === f.governance_group);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setError(null); setBusy(true);
    try {
      onSaved(await api.post<GovAction>("/api/tech/actions", { ...f, owner_id: Number(f.owner_id), meeting_id: f.meeting_id ? Number(f.meeting_id) : null }));
    } catch (x: any) { setError(x.message); } finally { setBusy(false); }
  };
  return (
    <Drawer title="Raise an action" sub="It joins the action log with an owner, a due date and a history of every change" onClose={onClose}>
      <form onSubmit={submit} style={{ display: "grid", gap: 12 }}>
        <div className="grid g2" style={{ gap: 10 }}>
          <label className="field">Group<select value={f.governance_group} onChange={(e) => setF({ ...f, governance_group: e.target.value as Group, meeting_id: "" })}><option value="SE">{GROUP_LABEL.SE}</option><option value="IE">{GROUP_LABEL.IE}</option></select></label>
          <label className="field">Source<select value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}>{["Forum", "Audit", "Resilience", "Strategy"].map((s) => <option key={s}>{s}</option>)}</select></label>
        </div>
        <label className="field">Title<input required minLength={5} maxLength={220} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} placeholder="e.g. Present a recovery plan for TP-SE-05" /></label>
        <label className="field">Description<textarea rows={3} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></label>
        <div className="grid g2" style={{ gap: 10 }}>
          <label className="field">Owner<select required value={f.owner_id} onChange={(e) => setF({ ...f, owner_id: e.target.value })}>
            <option value="">Choose an owner…</option>
            {[...people].sort((x, y) => x.name.localeCompare(y.name)).map((p) => <option key={p.id} value={p.id}>{p.name} · {p.title}</option>)}
          </select></label>
          <label className="field">Due date<input required type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} /></label>
          <label className="field">Priority<select value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>{["Critical", "High", "Medium", "Low"].map((s) => <option key={s}>{s}</option>)}</select></label>
          <label className="field">Raised at meeting (optional)<select value={f.meeting_id} onChange={(e) => setF({ ...f, meeting_id: e.target.value })}>
            <option value="">Not linked to a meeting</option>
            {[...groupMeetings].reverse().map((m) => <option key={m.id} value={m.id}>{m.meeting_ref} · {fmtDate(m.meeting_date)}</option>)}
          </select></label>
        </div>
        {error && <div className="notice err">{error}</div>}
        <div className="row"><button className="primary" type="submit" disabled={busy}>Raise action</button><button type="button" onClick={onClose}>Cancel</button></div>
      </form>
    </Drawer>
  );
}
