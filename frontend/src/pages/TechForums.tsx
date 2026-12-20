import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, getSession, techDocument } from "../api";
import { GroupSwitch, GROUP_LABEL } from "../components/tech";
import { Card, DataTable, Drawer, ErrorBox, fmtDate, Loading, PageHead, Status, Tabs, toast, uniq, useApi } from "../components/ui";
import type { Forum, Group, MeetingDetail, MeetingRow, TechSummary } from "../types";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const CELL: Record<string, [string, string]> = {
  "Minutes Approved": ["✓", "b-good"], Held: ["◆", "b-warn"], "Pack Issued": ["●", "b-blue"], Scheduled: ["○", "b-neutral"],
};

function PackCell({ m }: { m: MeetingRow }) {
  if (!m.pack_issued_at) return <span className="faint">due {fmtDate(m.pack_due_date)}</span>;
  return (
    <span>
      {fmtDate(m.pack_issued_at)} <span className="faint">{m.pack_version}</span>
      {m.pack_late_days > 0 && <span className="badge b-warn" style={{ marginLeft: 6 }}>▲ {m.pack_late_days}d late</span>}
    </span>
  );
}

function MinutesCell({ m }: { m: MeetingRow }) {
  if (m.minutes_approved_at) return <span>Approved {fmtDate(m.minutes_approved_at)}</span>;
  if (m.minutes_circulated_at) return <span>Circulated {fmtDate(m.minutes_circulated_at)}{m.minutes_circulated_at > m.minutes_due_date ? <span className="badge b-warn" style={{ marginLeft: 6 }}>▲ late</span> : null}</span>;
  if (m.status === "Held") return <span className="faint">due {fmtDate(m.minutes_due_date)}</span>;
  return <span className="faint">—</span>;
}

export default function TechForums() {
  const forums = useApi<Forum[]>("/api/tech/forums");
  const meetings = useApi<MeetingRow[]>("/api/tech/meetings");
  const summary = useApi<TechSummary>("/api/tech/summary");
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState("Meetings");
  const [group, setGroup] = useState<Group | "ALL">("ALL");
  const [forumCode, setForumCode] = useState("");
  const [status, setStatus] = useState("");
  const [open, setOpen] = useState<MeetingDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const canWrite = getSession()?.role !== "auditor";

  const openMeeting = async (id: number) => {
    try { setOpen(await api.get<MeetingDetail>(`/api/tech/meetings/${id}`)); } catch (e: any) { toast(e.message, true); }
  };
  useEffect(() => {
    const id = Number(params.get("meeting"));
    if (id) openMeeting(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const rows = useMemo(() => (meetings.data ?? []).filter((m) => (group === "ALL" || m.governance_group === group) &&
    (!forumCode || m.forum_code === forumCode) && (!status || m.status === status)), [meetings.data, group, forumCode, status]);
  const err = forums.error || meetings.error || summary.error;
  if (err) return <ErrorBox error={err} />;
  if (!forums.data || !meetings.data || !summary.data) return <Loading what="forums" />;
  const asOf = summary.data.reporting_date;
  const fs = forums.data.filter((f) => group === "ALL" || f.governance_group === group);

  const close = () => { setOpen(null); if (params.get("meeting")) setParams({}, { replace: true }); };
  const step = async (path: string, done: string) => {
    if (!open) return;
    setBusy(true);
    try {
      const d = await api.post<MeetingDetail>(`/api/tech/meetings/${open.id}/${path}`);
      setOpen(d);
      meetings.setData(meetings.data!.map((m) => (m.id === d.id ? { ...m, ...d, actions_raised: m.actions_raised } : m)));
      toast(`${d.meeting_ref}: ${done}`);
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };
  const doc = async (kind: "pack" | "minutes", mode: "view" | "download") => {
    if (!open) return;
    try { await techDocument({ kind, meetingId: open.id, meetingRef: open.meeting_ref }, mode); } catch (e: any) { toast(e.message, true); }
  };
  const held = open && (open.status === "Held" || open.status === "Minutes Approved");

  return (
    <>
      <PageHead title="Forums and meetings"
        desc="The technology forums, committees and boards for the SE and the Irish entities: terms of reference, membership and attendance, the meeting calendar with pack and minutes timeliness, agendas, minutes, decisions and the actions each meeting raised. Packs are generated from the platform's records as of the pack date."
        actions={<GroupSwitch value={group} onChange={(g) => { setGroup(g); setForumCode(""); }} all />} />
      <Tabs tabs={["Meetings", "Forums"]} value={tab} onChange={setTab} />

      {tab === "Meetings" ? (
        <>
          <Card title="2026 governance calendar" sub="click a meeting to open it" right={
            <div className="legend">{Object.entries(CELL).map(([k, [icon]]) => <span key={k}>{icon} {k}</span>)}<span>▲ pack late</span></div>}>
            <div className="table-wrap" style={{ maxHeight: "none" }}>
              <table>
                <thead><tr><th>Forum</th>{MONTHS.map((m) => <th key={m} style={{ textAlign: "center" }}>{m}</th>)}</tr></thead>
                <tbody>
                  {fs.map((f) => (
                    <tr key={f.code}>
                      <td style={{ whiteSpace: "nowrap" }}><b className="mono">{f.code}</b> <span className="faint">{f.forum_type}</span></td>
                      {MONTHS.map((_, i) => {
                        const m = meetings.data!.find((x) => x.forum_code === f.code && Number(x.meeting_date.slice(5, 7)) === i + 1);
                        if (!m) return <td key={i} />;
                        const [icon, cls] = CELL[m.status] ?? ["○", "b-neutral"];
                        return (
                          <td key={i} style={{ textAlign: "center", padding: "6px 3px" }}>
                            <button className={`badge cal-chip ${cls}`}
                              title={`${m.meeting_ref} · ${fmtDate(m.meeting_date)} · ${m.status}${m.pack_late_days ? ` · pack ${m.pack_late_days} business days late` : ""}`}
                              aria-label={`${m.meeting_ref}, ${m.status}`} onClick={() => openMeeting(m.id)}>
                              {icon} {m.meeting_date.slice(8, 10)}{m.pack_late_days > 0 ? " ▲" : ""}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          <Card title="Meetings" className="mt">
            <div className="filters">
              <select value={forumCode} onChange={(e) => setForumCode(e.target.value)} aria-label="Forum"><option value="">All forums</option>{fs.map((f) => <option key={f.code} value={f.code}>{f.code} · {f.name}</option>)}</select>
              <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status"><option value="">All statuses</option>{uniq(meetings.data.map((m) => m.status)).map((s) => <option key={s}>{s}</option>)}</select>
            </div>
            <DataTable<MeetingRow> rows={rows} onRow={(m) => openMeeting(m.id)} selectedId={open?.id} cols={[
              { key: "meeting_date", label: "Date", render: (m) => <span style={{ whiteSpace: "nowrap" }}>{fmtDate(m.meeting_date)}</span> },
              { key: "meeting_ref", label: "Meeting", render: (m) => <div className="cell-wide"><span className="mono">{m.meeting_ref}</span><div className="faint">{m.forum_name}</div></div> },
              { key: "status", label: "Status", render: (m) => <Status s={m.status} /> },
              { key: "pack_issued_at", label: "Pack", render: (m) => <PackCell m={m} />, sort: (m) => m.pack_late_days },
              { key: "minutes_circulated_at", label: "Minutes", render: (m) => <MinutesCell m={m} /> },
              { key: "quorum_met", label: "Quorum", render: (m) => (m.quorum_met === null ? <span className="faint">—</span> : m.quorum_met ? <span className="badge b-good">✓ Quorate</span> : <span className="badge b-bad">✕ Not quorate</span>) },
              { key: "decisions", label: "Decisions", num: true },
              { key: "actions_raised", label: "Actions", num: true, render: (m) => String(m.actions_raised ?? 0) },
            ]} />
          </Card>
        </>
      ) : (
        <div className="grid g2">
          {fs.map((f) => {
            const torOverdue = f.tor_review_due < asOf;
            return (
              <Card key={f.code} title={<>{f.name}</>} sub={<span className="mono">{f.code}</span>} right={<span className="badge b-neutral">{f.forum_type}</span>}>
                <p className="muted" style={{ marginTop: 0 }}>{f.purpose}</p>
                <dl className="kv">
                  <dt>Group</dt><dd>{GROUP_LABEL[f.governance_group]} · {f.legal_entity}</dd>
                  <dt>Chair / secretary</dt><dd>{f.chair} / {f.secretary}</dd>
                  <dt>Frequency and quorum</dt><dd>{f.frequency}, quorum {f.quorum} voting members</dd>
                  <dt>Escalates to</dt><dd>{f.parent_forum ?? "None (top of the escalation route)"}</dd>
                  <dt>Pack and minutes</dt><dd>Pack {f.pack_lead_days} business days before; draft minutes within {f.minutes_days} business days</dd>
                  <dt>Terms of reference</dt><dd>Reviewed {fmtDate(f.tor_last_reviewed)}; next due {fmtDate(f.tor_review_due)} {torOverdue && <span className="badge b-bad">▲ Review overdue</span>}</dd>
                  <dt>Meetings held</dt><dd>{f.meetings_held} in 2026{f.next_meeting ? <> · next <button className="ghost" onClick={() => openMeeting(f.next_meeting!.id)}>{fmtDate(f.next_meeting.meeting_date)}</button></> : null}</dd>
                  <dt>Open actions</dt><dd>{f.open_actions}</dd>
                </dl>
                <h3 className="mt" style={{ marginBottom: 8 }}>Members</h3>
                <div className="table-wrap" style={{ maxHeight: 280 }}>
                  <table>
                    <thead><tr><th>Name</th><th>Role</th><th className="num">Attendance</th></tr></thead>
                    <tbody>{f.members.map((m) => (
                      <tr key={m.stakeholder_id}>
                        <td>{m.name}<div className="faint">{m.title}</div></td>
                        <td>{m.role}{!m.voting && <span className="faint"> · non-voting</span>}</td>
                        <td className="num">{m.attendance_pct === null ? "—" : (
                          <span style={{ color: m.voting && m.attendance_pct < 75 ? "#a3191a" : undefined }}>{m.attendance_pct}%{m.voting && m.attendance_pct < 75 ? " ▲" : ""}</span>)}</td>
                      </tr>))}
                    </tbody>
                  </table>
                </div>
                <div className="faint" style={{ marginTop: 6 }}>Voting members below 75% attendance are flagged by record check RC-05.</div>
              </Card>
            );
          })}
        </div>
      )}

      {open && (
        <Drawer title={open.title} sub={<><span className="mono">{open.meeting_ref}</span> · {fmtDate(open.meeting_date)} · {open.location}</>} onClose={close}>
          <div className="row" style={{ marginBottom: 12 }}>
            <Status s={open.status} />
            {open.quorum_met === true && <span className="badge b-good">✓ Quorate</span>}
            {open.quorum_met === false && <span className="badge b-bad">✕ Not quorate (quorum {open.quorum})</span>}
            {open.pack_late_days > 0 && <span className="badge b-warn">▲ Pack {open.pack_late_days} business days late</span>}
          </div>
          <div className="row" style={{ marginBottom: 14 }}>
            <button className="primary" onClick={() => doc("pack", "view")}>{open.pack_issued_at ? "View pack" : "View draft pack"}</button>
            <button onClick={() => doc("pack", "download")}>⬇ Pack</button>
            {held && <button onClick={() => doc("minutes", "view")}>View minutes</button>}
            {held && <button onClick={() => doc("minutes", "download")}>⬇ Minutes</button>}
            {canWrite && (open.status === "Scheduled" || open.status === "Pack Issued") && (
              <button disabled={busy} onClick={() => step("issue-pack", open.pack_issued_at ? "pack re-issued" : "pack issued")}>{open.pack_issued_at ? "Re-issue pack" : "Issue pack"}</button>)}
            {canWrite && open.status === "Held" && <button disabled={busy} onClick={() => step("circulate-minutes", "draft minutes circulated")}>Circulate minutes</button>}
            {canWrite && open.status === "Held" && open.minutes_circulated_at && <button disabled={busy} onClick={() => step("approve-minutes", "minutes approved")}>Approve minutes</button>}
          </div>
          <dl className="kv">
            <dt>Chair / secretary</dt><dd>{open.chair} / {open.secretary}</dd>
            <dt>Pack</dt><dd>Due {fmtDate(open.pack_due_date)}{open.pack_issued_at ? `; issued ${fmtDate(open.pack_issued_at)} (${open.pack_version})` : "; not yet issued"}</dd>
            <dt>Minutes</dt><dd>Due {fmtDate(open.minutes_due_date)}{open.minutes_circulated_at ? `; circulated ${fmtDate(open.minutes_circulated_at)}` : ""}{open.minutes_approved_at ? `; approved ${fmtDate(open.minutes_approved_at)}` : ""}</dd>
            <dt>Previous / next</dt><dd>{open.previous_meeting_ref ?? "—"} / {open.next_meeting_ref ?? "—"}</dd>
          </dl>

          <h3 className="mt" style={{ marginBottom: 8 }}>Agenda</h3>
          <div className="table-wrap" style={{ maxHeight: "none" }}>
            <table>
              <thead><tr><th>Time</th><th>Item</th><th className="hide-sm">Presenter</th><th className="hide-sm">Paper</th></tr></thead>
              <tbody>{open.agenda.map((i) => (
                <tr key={i.id}>
                  <td className="mono">{i.start_time}</td>
                  <td>{i.seq}. {i.title}<div className="faint">{i.item_type}, {i.duration_minutes} min<span className="show-sm">{i.presenter ? `, ${i.presenter}` : ""}{i.paper_ref ? `, paper ${i.paper_ref}` : ""}</span></div></td>
                  <td className="hide-sm">{i.presenter ?? "—"}</td>
                  <td className="mono faint hide-sm">{i.paper_ref ?? "—"}</td>
                </tr>))}
              </tbody>
            </table>
          </div>

          {open.attendance.length > 0 && (
            <>
              <h3 className="mt" style={{ marginBottom: 8 }}>Attendance</h3>
              <div className="row" style={{ gap: 6 }}>
                {open.attendance.map((a, k) => (
                  <span key={k} className={`badge ${a.status === "Present" ? "b-good" : a.status === "Delegate" ? "b-blue" : a.status === "Absent" ? "b-bad" : "b-neutral"}`} title={`${a.title ?? ""} · ${a.role}`}>
                    {a.status === "Present" ? "✓" : a.status === "Delegate" ? "↻" : a.status === "Absent" ? "✕" : "–"} {a.name}{a.voting ? "" : " (non-voting)"}
                  </span>
                ))}
              </div>
            </>
          )}

          {open.minutes.length > 0 && (
            <>
              <h3 className="mt" style={{ marginBottom: 8 }}>Minutes and decisions</h3>
              <div style={{ display: "grid", gap: 8 }}>
                {open.minutes.map((e, k) => {
                  const item = open.agenda.find((i) => i.seq === e.agenda_seq);
                  return (
                    <div key={k} className="card" style={{ padding: 11, borderColor: e.kind === "Decision" ? "#cbd8fa" : undefined }}>
                      <div className="row" style={{ marginBottom: 3 }}>
                        <span className={`badge ${e.kind === "Decision" ? "b-blue" : "b-neutral"}`}>{e.kind === "Decision" ? "◆ Decision" : e.kind}</span>
                        {e.decision_ref && <span className="mono faint">{e.decision_ref}</span>}
                        {item && <span className="faint">{item.seq}. {item.title}</span>}
                      </div>
                      <div style={{ fontSize: 13.5 }}>{e.text}</div>
                    </div>
                  );
                })}
              </div>
            </>
          )}

          <h3 className="mt" style={{ marginBottom: 8 }}>Actions raised ({open.actions.length})</h3>
          {open.actions.length ? (
            <div className="table-wrap" style={{ maxHeight: "none" }}>
              <table>
                <thead><tr><th>Action</th><th>Owner</th><th>Due</th><th>Status</th></tr></thead>
                <tbody>{open.actions.map((a) => (
                  <tr key={a.id}>
                    <td><div className="cell-wide"><span className="mono">{a.action_ref}</span><div>{a.title}</div></div></td>
                    <td>{a.owner ?? <span className="badge b-bad">▲ No owner</span>}</td>
                    <td style={{ whiteSpace: "nowrap", color: a.overdue ? "#a3191a" : undefined }}>{fmtDate(a.due_date)}{a.overdue ? ` · ${a.days_overdue}d overdue` : ""}</td>
                    <td><Status s={a.status} /></td>
                  </tr>))}
                </tbody>
              </table>
            </div>
          ) : <div className="faint">{held ? "No actions were raised." : "The meeting has not been held yet."}</div>}
        </Drawer>
      )}
    </>
  );
}
