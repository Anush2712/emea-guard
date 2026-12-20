import { useMemo, useState } from "react";
import { Chart, SERIES } from "../components/Chart";
import { fmtK, fmtM, fmtPct, GroupSwitch, GROUP_LABEL, monthLabel, monthShort, Rag, RAG_COLOR } from "../components/tech";
import { Bar, Card, DataTable, Drawer, ErrorBox, fmtDate, Kpi, Loading, PageHead, Tabs, useApi, useIsMobile } from "../components/ui";
import type { Group, Objective, Strategy, TechProject, TechSummary } from "../types";

const varianceColor = (v: number | null) => (v === null ? undefined : Math.abs(v) > 5 ? "#a3191a" : undefined);
const budgetVar = (p: TechProject) => (p.latest ? (100 * (p.latest.forecast_k - p.budget_k)) / p.budget_k : null);
const ragInconsistent = (p: TechProject) => p.latest?.rag_overall === "Green" && (p.latest.rag_schedule === "Red" || p.latest.rag_budget === "Red");

function ObjectiveRow({ o }: { o: Objective }) {
  const fmt = (v: number) => `${Number(v.toFixed(1))}${o.unit === "%" ? "%" : ""}`;
  return (
    <div className="card" style={{ padding: 12, display: "grid", gap: 6 }}>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", flexWrap: "nowrap" }}>
        <div style={{ minWidth: 0 }}>
          <div className="faint"><span className="mono">{o.code}</span> · {o.pillar}</div>
          <div style={{ fontWeight: 600 }}>{o.title}</div>
        </div>
        <Rag r={o.rag} label={o.status} />
      </div>
      <div className="row" style={{ flexWrap: "nowrap" }}>
        <span className="faint" style={{ minWidth: 70 }}>{fmt(o.baseline)}</span>
        <div style={{ flex: 1 }}><Bar pct={o.progress_pct} color={RAG_COLOR[o.rag]} /></div>
        <span className="faint" style={{ minWidth: 70, textAlign: "right" }}>target {fmt(o.target)}</span>
      </div>
      <div className="faint">{o.metric}: now <b style={{ color: "var(--ink)" }}>{fmt(o.current)}</b> ({o.progress_pct}% of the way, {o.direction === "lower" ? "lower is better" : "higher is better"}) · due {fmtDate(o.target_date)} · {o.owner}</div>
      <div className="row" style={{ gap: 4 }}>
        {o.projects.length ? o.projects.map((p) => <span key={p} className="badge b-neutral mono">{p}</span>)
          : <span className="badge b-bad">▲ No project delivers this objective (RC-21)</span>}
      </div>
    </div>
  );
}

export default function TechPortfolio() {
  const strategies = useApi<Strategy[]>("/api/tech/strategy");
  const projects = useApi<TechProject[]>("/api/tech/projects");
  const summary = useApi<TechSummary>("/api/tech/summary");
  const [group, setGroup] = useState<Group | "ALL">("ALL");
  const [tab, setTab] = useState("Project portfolio");
  const [open, setOpen] = useState<TechProject | null>(null);
  const mobile = useIsMobile();
  const ps = useMemo(() => (projects.data ?? []).filter((p) => group === "ALL" || p.governance_group === group), [projects.data, group]);

  const err = strategies.error || projects.error || summary.error;
  if (err) return <ErrorBox error={err} />;
  if (!strategies.data || !projects.data || !summary.data) return <Loading what="portfolio" />;
  const asOf = summary.data.reporting_date;
  const active = ps.filter((p) => p.latest && p.latest.percent_complete < 100);
  const budget = active.reduce((s, p) => s + p.budget_k, 0);
  const forecast = active.reduce((s, p) => s + (p.latest?.forecast_k ?? 0), 0);
  const breaks = ps.filter((p) => p.reconciliation_variance_pct !== null && Math.abs(p.reconciliation_variance_pct) > 5);
  const strats = strategies.data.filter((s) => group === "ALL" || s.governance_group === group);
  const objectives = strats.flatMap((s) => s.objectives);

  return (
    <>
      <PageHead title="Strategy and portfolio"
        desc="The SE and Irish technology strategies and their objectives, and the project portfolio tracked with Finance and Product: monthly status, forecast against budget, and actuals reconciled to the Finance ledger."
        actions={<GroupSwitch value={group} onChange={setGroup} all />} />
      <div className="grid g6">
        <Kpi label="Active projects" value={active.length} hint={`${ps.length - active.length} closed`} />
        <Kpi label="Reporting Red" value={active.filter((p) => p.latest?.rag_overall === "Red").length} hint={`${active.filter((p) => p.latest?.rag_overall === "Amber").length} Amber`} />
        <Kpi label="Forecast vs budget" value={fmtPct(budget ? (100 * (forecast - budget)) / budget : 0)} hint={`${fmtM(forecast)} vs ${fmtM(budget)}`} />
        <Kpi label="Reconciliation breaks" value={breaks.length} hint="Reported actuals over 5% from the ledger" />
        <Kpi label="Objectives at risk or off track" value={objectives.filter((o) => o.status === "At Risk" || o.status === "Off Track").length} hint={`of ${objectives.length} objectives`} />
        <Kpi label="Objectives with no project" value={objectives.filter((o) => !o.projects.length).length} hint="Flagged by record check RC-21" />
      </div>
      <div className="mt"><Tabs tabs={["Project portfolio", "Technology strategy", "Finance reconciliation"]} value={tab} onChange={setTab} /></div>

      {tab === "Project portfolio" && (
        <Card title="Strategic projects" sub="latest monthly status report">
          <DataTable<TechProject> rows={ps} onRow={setOpen} selectedId={open?.id} cols={[
            { key: "code", label: "Project", render: (p) => <div className="cell-wide"><span className="mono faint">{p.code}</span><div>{p.name}</div></div> },
            { key: "governance_group", label: "Group" },
            { key: "rag", label: "Overall", render: (p) => (
              <span className="row" style={{ gap: 4 }}>
                <Rag r={p.latest?.rag_overall} />
                {ragInconsistent(p) && <span className="badge b-warn" title="Reported Green while the schedule or budget is Red (record check RC-15)">▲ Check RAG</span>}
              </span>), sort: (p) => ["Green", "Amber", "Red"].indexOf(p.latest?.rag_overall ?? "") },
            { key: "rag_s", label: "Schedule · budget", render: (p) => <span className="row" style={{ gap: 4, flexWrap: "nowrap" }}><Rag r={p.latest?.rag_schedule} /><Rag r={p.latest?.rag_budget} /></span> },
            { key: "budget_k", label: "Budget", num: true, render: (p) => fmtK(p.budget_k) },
            { key: "forecast", label: "Forecast", num: true, sort: (p) => p.latest?.forecast_k ?? 0, render: (p) => (
              <span>{fmtK(p.latest?.forecast_k)}<div className="faint" style={{ color: (budgetVar(p) ?? 0) > 10 ? "#a3191a" : undefined }}>{fmtPct(budgetVar(p))}</div></span>) },
            { key: "actuals", label: "Actuals · ledger", num: true, sort: (p) => p.latest?.actuals_to_date_k ?? 0, render: (p) => (
              <span>{fmtK(p.latest?.actuals_to_date_k)}<div className="faint">{fmtK(p.ledger_to_date_k)}</div></span>) },
            { key: "reconciliation_variance_pct", label: "Variance", num: true, render: (p) => (
              <span style={{ color: varianceColor(p.reconciliation_variance_pct), fontWeight: varianceColor(p.reconciliation_variance_pct) ? 650 : undefined }}>
                {fmtPct(p.reconciliation_variance_pct)}{varianceColor(p.reconciliation_variance_pct) ? " ▲" : ""}</span>) },
            { key: "complete", label: "Complete", sort: (p) => p.latest?.percent_complete ?? 0, render: (p) => (
              <div style={{ minWidth: 90 }}><Bar pct={p.latest?.percent_complete ?? 0} /><div className="faint">{p.latest?.percent_complete ?? 0}% · {p.phase}</div></div>) },
            { key: "people", label: "Sponsor · tech lead", render: (p) => <span className="faint">{p.business_sponsor}<br />{p.tech_lead}</span> },
          ]} />
          <div className="faint" style={{ marginTop: 8 }}>Variance compares the actuals each project reports with the Finance ledger to the same month; more than 5% is a reconciliation break (record check RC-13).</div>
        </Card>
      )}

      {tab === "Technology strategy" && (
        <div className="grid g2">
          {strats.map((s) => {
            const overdue = s.review_due < asOf;
            return (
              <Card key={s.code} title={s.name} sub={`v${s.version} · ${s.horizon}`}>
                <p className="muted" style={{ marginTop: 0 }}>{s.summary}</p>
                <dl className="kv" style={{ marginBottom: 12 }}>
                  <dt>Owner</dt><dd>{s.owner} · {GROUP_LABEL[s.governance_group]} ({s.legal_entity})</dd>
                  <dt>Approved</dt><dd>{fmtDate(s.approved_at)} by {s.approved_by}</dd>
                  <dt>Annual review</dt><dd>Last {fmtDate(s.last_reviewed)}; due {fmtDate(s.review_due)} {overdue && <span className="badge b-bad">▲ Review overdue</span>}</dd>
                </dl>
                <div style={{ display: "grid", gap: 8 }}>{s.objectives.map((o) => <ObjectiveRow key={o.code} o={o} />)}</div>
              </Card>
            );
          })}
        </div>
      )}

      {tab === "Finance reconciliation" && (
        <div className="grid g2">
          <Card title="Reported actuals vs Finance ledger" sub="latest reporting month per project">
            <Chart height={Math.max(260, ps.length * 24)} label={`Reconciliation variance by project; ${breaks.length} projects outside the 5% tolerance`} data={[{
              type: "bar", orientation: "h", y: ps.map((p) => p.code), x: ps.map((p) => p.reconciliation_variance_pct ?? 0),
              marker: { color: ps.map((p) => (Math.abs(p.reconciliation_variance_pct ?? 0) > 5 ? RAG_COLOR.Red : SERIES[0])) },
              text: ps.map((p) => fmtPct(p.reconciliation_variance_pct)), textposition: "outside", cliponaxis: false,
              hovertemplate: "%{y}: %{x:.1f}%<extra></extra>",
            }]} layout={{ margin: { l: 80, r: 50, t: 4, b: 30 }, xaxis: { title: { text: "Variance % (reported vs ledger)" }, zeroline: true },
              shapes: [-5, 5].map((x) => ({ type: "line" as const, x0: x, x1: x, yref: "paper" as const, y0: 0, y1: 1, line: { color: "#dc3c3d", dash: "dot" as const, width: 1 } })) }} />
            <div className="faint">Dotted lines: the ±5% tolerance.</div>
          </Card>
          <Card title="Reconciliation breaks" sub={`${breaks.length} to resolve with the Finance partners`}>
            <DataTable<TechProject> rows={breaks} onRow={setOpen} empty="No breaks: every project reconciles within 5%." cols={[
              { key: "code", label: "Project", render: (p) => <><span className="mono">{p.code}</span><div className="faint">{p.name}</div></> },
              { key: "period", label: "Month", render: (p) => (p.latest ? monthLabel(p.latest.period) : "—") },
              { key: "reported", label: "Reported", num: true, render: (p) => fmtK(p.latest?.actuals_to_date_k) },
              { key: "ledger_to_date_k", label: "Ledger", num: true, render: (p) => fmtK(p.ledger_to_date_k) },
              { key: "reconciliation_variance_pct", label: "Variance", num: true, render: (p) => <b style={{ color: "#a3191a" }}>{fmtPct(p.reconciliation_variance_pct)}</b> },
              { key: "finance_partner", label: "Finance partner" },
            ]} />
          </Card>
        </div>
      )}

      {open && (
        <Drawer title={`${open.code} · ${open.name}`} sub={`${GROUP_LABEL[open.governance_group]} · ${open.legal_entity} · ${open.phase}`} onClose={() => setOpen(null)}>
          <div className="row" style={{ marginBottom: 12 }}>
            <Rag r={open.latest?.rag_overall} label={`Overall ${open.latest?.rag_overall ?? "—"}`} />
            <Rag r={open.latest?.rag_schedule} label={`Schedule ${open.latest?.rag_schedule ?? "—"}`} />
            <Rag r={open.latest?.rag_budget} label={`Budget ${open.latest?.rag_budget ?? "—"}`} />
            <Rag r={open.latest?.rag_scope} label={`Scope ${open.latest?.rag_scope ?? "—"}`} />
          </div>
          <p className="muted" style={{ marginTop: 0 }}>{open.description}</p>
          <dl className="kv">
            <dt>Objective</dt><dd>{open.objective_code ? `${open.objective_code} · ${open.objective_title}` : "Not linked to a strategic objective"}</dd>
            {open.regulatory_driver && <><dt>Regulatory driver</dt><dd>{open.regulatory_driver}</dd></>}
            <dt>Business sponsor</dt><dd>{open.business_sponsor ?? "—"}</dd>
            <dt>Technology lead</dt><dd>{open.tech_lead ?? "—"}</dd>
            <dt>Product owner</dt><dd>{open.product_owner ?? "—"}</dd>
            <dt>Finance partner</dt><dd>{open.finance_partner ?? "—"}</dd>
            <dt>Plan</dt><dd>{fmtDate(open.start_date)} → {fmtDate(open.planned_end)}{open.latest ? <>; forecast end <b style={{ color: open.latest.forecast_end > open.planned_end ? "#a3191a" : undefined }}>{fmtDate(open.latest.forecast_end)}</b></> : null}</dd>
            <dt>Budget</dt><dd>{fmtM(open.budget_k)}; forecast {fmtM(open.latest?.forecast_k)} ({fmtPct(budgetVar(open))})</dd>
            <dt>Actuals</dt><dd>Reported {fmtM(open.latest?.actuals_to_date_k)}; ledger {fmtM(open.ledger_to_date_k)} <span style={{ color: varianceColor(open.reconciliation_variance_pct) }}>({fmtPct(open.reconciliation_variance_pct)})</span></dd>
            {open.latest && <><dt>Latest report</dt><dd>{monthLabel(open.latest.period)}, submitted {fmtDate(open.latest.report_date)}: {open.latest.summary}</dd></>}
          </dl>
          {open.history.length > 0 && (
            <>
              <h3 className="mt" style={{ marginBottom: 6 }}>Forecast, reported actuals and Finance ledger (EUR m)</h3>
              <Chart height={240} label={`${open.code}: forecast, reported actuals and Finance ledger by month against a budget of ${fmtM(open.budget_k)}`} data={[
                { type: "scatter", mode: "lines+markers", name: "Forecast at completion", x: open.history.map((h) => h.period), y: open.history.map((h) => h.forecast_k / 1000), line: { color: SERIES[1], width: 2 } },
                { type: "scatter", mode: "lines+markers", name: "Reported actuals", x: open.history.map((h) => h.period), y: open.history.map((h) => h.actuals_to_date_k / 1000), line: { color: SERIES[0], width: 2 } },
                { type: "scatter", mode: "lines", name: "Finance ledger", x: open.history.map((h) => h.period), y: open.history.map((h) => h.ledger_k / 1000), line: { color: "#5b6576", width: 1.5, dash: "dot" } },
              ]} layout={{ showlegend: true, legend: { orientation: "h", y: -0.25 }, margin: { l: 44, r: 10, t: 6, b: mobile ? 70 : 54 },
                shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: open.budget_k / 1000, y1: open.budget_k / 1000, line: { color: "#8a93a3", dash: "dash", width: 1 } }],
                annotations: [{ xref: "paper", x: 0, y: open.budget_k / 1000, text: "Approved budget", showarrow: false, xanchor: "left", yanchor: "bottom", font: { size: 11, color: "#5b6576" } }] }} />
              <h3 className="mt" style={{ marginBottom: 6 }}>RAG history</h3>
              <div className="row" style={{ gap: 4 }}>
                {open.history.map((h) => <span key={h.period} title={`${monthLabel(h.period)}: ${h.rag_overall}, ${h.percent_complete}% complete`}><Rag r={h.rag_overall} label={`${monthShort(h.period)} ${h.rag_overall}`} /></span>)}
              </div>
            </>
          )}
        </Drawer>
      )}
    </>
  );
}
