import { Link, useNavigate } from "react-router-dom";
import { techDocument } from "../api";
import { Chart, SERIES } from "../components/Chart";
import { fmtVal, GroupSwitch, GROUP_LABEL, monthLabel, Rag, RagCounts, RAG_COLOR, Spark, fmtM, fmtPct, useGroup } from "../components/tech";
import { Card, ErrorBox, fmtDate, Kpi, Loading, PageHead, Status, toast, useApi, useIsMobile } from "../components/ui";
import type { MeetingRow, ScorecardRow, TechSummary } from "../types";

function threshold(k: ScorecardRow) {
  const op = k.direction === "higher" ? "≥" : "≤";
  return `Green ${op} ${fmtVal(k.green, k.unit)} · Amber ${op} ${fmtVal(k.amber, k.unit)}`;
}

function KpiTile({ k }: { k: ScorecardRow }) {
  const delta = k.value !== null && k.prev_value !== null ? k.value - k.prev_value : null;
  const better = delta === null || delta === 0 ? null : (delta > 0) === (k.direction === "higher");
  return (
    <div className={`card kpi-tile ${k.rag === "Red" ? "is-red" : ""}`}>
      <div className="head">
        <div style={{ minWidth: 0 }}>
          <div className="faint"><span className="mono">{k.code}</span>{k.derived ? " · derived from records" : ""}</div>
          <div className="name">{k.name}</div>
        </div>
        <Rag r={k.rag} />
      </div>
      <div className="body">
        <div>
          <span className="val">{fmtVal(k.value, k.unit)}</span>
          {delta !== null && delta !== 0 && (
            <span className="faint" style={{ marginLeft: 6, color: better ? "#0b6b1b" : "#a3191a" }}
              aria-label={`${better ? "better" : "worse"} than last month by ${fmtVal(Math.abs(delta), k.unit)}`}>
              {delta > 0 ? "▲" : "▼"} {fmtVal(Math.abs(delta), k.unit)}
            </span>
          )}
        </div>
        <Spark values={k.trend.map((t) => t.value)} rags={k.trend.map((t) => t.rag)} label={`${k.name}: ${k.trend.length}-month trend, latest ${fmtVal(k.value, k.unit)}`} />
      </div>
      <div className="faint">{threshold(k)}</div>
    </div>
  );
}

export default function TechOverview() {
  const { data, error } = useApi<TechSummary>("/api/tech/summary");
  const [group, setGroup] = useGroup();
  const nav = useNavigate();
  const mobile = useIsMobile();
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading what="technology governance overview" />;
  const a = data.actions, rc = data.record_checks, res = data.resilience, au = data.audit;
  const p = data.portfolio[group];
  const cards = data.scorecard[group];
  const dl = async (fn: () => Promise<void>) => { try { await fn(); } catch (e: any) { toast(e.message, true); } };
  const meetings = data.next_meetings;

  return (
    <>
      <PageHead title="Technology governance"
        desc={<>Forums, KPIs, the project portfolio, DORA operational resilience, audit issues and record checks for EMEA Guard Bank SE and the Irish entities. Records as of {fmtDate(data.reporting_date)}; all data is synthetic.</>}
        actions={<>
          <button className="primary" onClick={() => dl(() => techDocument({ kind: "board", group }, "view"))}>Open board paper: {GROUP_LABEL[group]}</button>
          <button onClick={() => dl(() => techDocument({ kind: "workbook" }))}>⬇ Download governance workbook</button>
        </>} />

      <div className="grid g6">
        <Kpi label="Open actions" value={a.open} hint={`${a.total} in the action log`} />
        <Kpi label="Overdue actions" value={a.overdue} hint={`${a.escalation_due} need escalation`} />
        <Kpi label="Escalated, still open" value={a.escalated_open} hint="To the parent forum" />
        <Kpi label="Closed in 30 days" value={a.closed_30d} hint="With closure evidence" />
        <Kpi label="Record checks passed" value={rc.pass_rate?.toFixed(1) ?? "—"} unit="%" hint={`${rc.exceptions} exceptions in ${rc.records_tested} records`} />
        <Kpi label="Open audit issues" value={au.open} hint={`${au.past_due} past due · ${au.pending_validation} pending validation`} />
      </div>

      <Card className="mt wrap-head" title={`KPI scorecard: ${GROUP_LABEL[group]}`} sub={data.kpi_period ? `${monthLabel(data.kpi_period)} values` : undefined}
        right={<><RagCounts counts={data.rag_counts[group]} /><GroupSwitch value={group} onChange={setGroup} /></>}>
        <div className="kpi-grid">
          {cards.map((k) => <KpiTile key={k.code} k={k} />)}
        </div>
        <div className="faint" style={{ marginTop: 10 }}>
          Owners submit their KPIs by the 4th business day after month end. Derived KPIs are recomputed from the platform's records, and a record check flags any pack value that disagrees. <Link to="/tech/record-checks">Record checks →</Link>
        </div>
      </Card>

      <div className="grid g3 mt">
        <Card title="Next meetings" right={<Link to="/tech/forums">All forums →</Link>}>
          <div style={{ display: "grid", gap: 10 }}>
            {meetings.slice(0, 4).map((m: MeetingRow) => (
              <div key={m.id} className="meeting-line">
                <b style={{ fontSize: 13.5 }}>{m.forum_name}</b>
                <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
                  <span style={{ fontWeight: 600 }}>{fmtDate(m.meeting_date)}</span><Status s={m.status} />
                  <span className="faint">Pack {m.pack_issued_at ? `issued ${fmtDate(m.pack_issued_at)}` : `due ${fmtDate(m.pack_due_date)}`}</span>
                </div>
                <div className="row" style={{ gap: 2 }}>
                  <button className="ghost" onClick={() => dl(() => techDocument({ kind: "pack", meetingId: m.id, meetingRef: m.meeting_ref }, "view"))}>{m.pack_issued_at ? "Open pack" : "Open draft pack"}</button>
                  <button className="ghost" onClick={() => nav(`/tech/forums?meeting=${m.id}`)}>Agenda</button>
                </div>
              </div>
            ))}
            {meetings.length > 4 && <Link to="/tech/forums" className="faint">{meetings.length - 4} more scheduled in the calendar →</Link>}
            {!meetings.length && <div className="empty">No meetings are scheduled. Add the next meeting to the forum calendar.</div>}
          </div>
        </Card>

        <Card title={`Project portfolio: ${GROUP_LABEL[group]}`} right={<Link to="/tech/portfolio">Portfolio →</Link>}>
          <div className="row" style={{ marginBottom: 12 }}><RagCounts counts={{ Green: p.green, Amber: p.amber, Red: p.red }} /><span className="faint">{p.projects} active projects</span></div>
          <Chart height={160} label={`Portfolio: approved budget ${fmtM(p.budget_k)}, forecast ${fmtM(p.forecast_k)}, actuals to date ${fmtM(p.actuals_k)}`} data={[{
            type: "bar", orientation: "h", y: ["Actuals", "Forecast", "Budget"],
            x: [p.actuals_k / 1000, p.forecast_k / 1000, p.budget_k / 1000],
            marker: { color: [SERIES[0], p.variance_pct > 10 ? RAG_COLOR.Red : p.variance_pct > 5 ? RAG_COLOR.Amber : RAG_COLOR.Green, "#8a93a3"] },
            text: [fmtM(p.actuals_k), fmtM(p.forecast_k), fmtM(p.budget_k)], textposition: "outside", cliponaxis: false,
            customdata: ["Actuals to date", "Forecast at completion", "Approved budget"],
            hovertemplate: "%{customdata}: EUR %{x:.1f}m<extra></extra>",
          }]} layout={{ margin: { l: 70, r: mobile ? 84 : 76, t: 4, b: 24 }, xaxis: { showticklabels: !mobile } }} />
          <div className="faint">Forecast vs budget <b style={{ color: p.variance_pct > 10 ? "#a3191a" : p.variance_pct > 5 ? "#7a5500" : "#0b6b1b" }}>{fmtPct(p.variance_pct)}</b>. Actuals are reconciled monthly to the Finance ledger.</div>
        </Card>

        <Card title="Operational resilience" sub="YTD, both groups" right={<Link to="/tech/resilience">Resilience →</Link>}>
          <dl className="stat-list">
            <dt>ICT-related incidents</dt><dd>{res.incidents_ytd}</dd>
            <dt>Major under the DORA criteria</dt><dd>{res.major_incidents_ytd}</dd>
            <dt>Initial notifications late</dt><dd style={{ color: res.late_notifications ? "#a3191a" : undefined }}>{res.late_notifications ? `▲ ${res.late_notifications}` : 0}</dd>
            <dt>Scenario tests</dt><dd>{res.tests_ytd}</dd>
            <dt>Recovered outside impact tolerance</dt><dd style={{ color: res.tolerance_breaches_ytd ? "#a3191a" : undefined }}>{res.tolerance_breaches_ytd ? `▲ ${res.tolerance_breaches_ytd}` : 0}</dd>
            <dt>Critical ICT providers with a tested exit plan</dt><dd>{res.providers_exit_tested} of {res.providers_critical}</dd>
          </dl>
        </Card>
      </div>

      <div className="grid g2 mt">
        <Card title="Record checks over the year" sub="pass rate at each monthly run" right={<Link to="/tech/record-checks">Checks →</Link>}>
          <Chart height={240} label={`Record-check pass rate by monthly run, from ${rc.trend[0]?.pass_rate ?? "—"}% to ${rc.pass_rate ?? "—"}%`} data={[{
            type: "scatter", mode: "text+lines+markers" as any, x: rc.trend.map((t) => t.as_of), y: rc.trend.map((t) => t.pass_rate),
            line: { color: SERIES[0], width: 2.5 }, marker: { size: 7 },
            text: rc.trend.map((t, i) => (i === 0 || i === rc.trend.length - 1 ? `${t.pass_rate.toFixed(1)}%` : "")), textposition: "top center",
            customdata: rc.trend.map((t) => [t.exceptions, t.population]),
            hovertemplate: "%{x}: %{y:.1f}% passed<br>%{customdata[0]} exceptions in %{customdata[1]} records<extra></extra>",
          }]} layout={{ yaxis: { range: [70, 102], title: { text: "Records passing, %" } }, margin: { l: 54, r: 16, t: 10, b: 34 } }} />
          <div className="faint">{rc.open_follow_ups} follow-up actions are open. Each new exception opens one in the action log; it closes when the check passes.</div>
        </Card>
        <Card title="Open actions by source" right={<Link to="/tech/actions">Action log →</Link>}>
          <Chart height={200} label={`Open actions by source: ${Object.entries(a.by_source).map(([k, v]) => `${k} ${v}`).join(", ")}`} data={[{
            type: "bar", orientation: "h", y: Object.keys(a.by_source), x: Object.values(a.by_source), marker: { color: SERIES[0] },
            text: Object.values(a.by_source).map(String), textposition: "outside", cliponaxis: false, hovertemplate: "%{y}: %{x} open<extra></extra>",
          }]} layout={{ margin: { l: 100, r: 30, t: 4, b: 26 } }} />
          <div className="row" style={{ marginTop: 8 }}>
            {(["SE", "IE"] as const).map((g) => (
              <span key={g} className="badge b-neutral">{GROUP_LABEL[g]}: {a.by_group[g].open} open, {a.by_group[g].overdue} overdue</span>
            ))}
          </div>
          <div className="faint" style={{ marginTop: 8 }}>
            Audit and regulatory issues: {au.open} open, {au.critical_high_open} Critical or High, {au.past_due} past due. <Link to="/tech/audit-issues">Issues →</Link>
          </div>
        </Card>
      </div>
    </>
  );
}
