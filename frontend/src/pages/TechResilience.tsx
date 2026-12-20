import { useMemo, useState, type FormEvent } from "react";
import { api } from "../api";
import { Chart, SERIES } from "../components/Chart";
import { fmtStamp, GroupSwitch, GROUP_LABEL, hoursBetween, RAG_COLOR } from "../components/tech";
import { Card, DataTable, Drawer, ErrorBox, fmtDate, Kpi, Loading, PageHead, Status, Tabs, toast, useApi, useIsMobile } from "../components/ui";
import type { DoraResult, Group, IctIncident, IctProvider, IncidentFactsIn, ResiliencePayload } from "../types";

const CRITERIA: Record<string, string> = {
  clients: "Clients, counterparts, transactions", reputational: "Reputational impact", duration: "Duration and downtime",
  geographic: "Geographical spread", data_loss: "Data losses", economic: "Economic impact", malicious_access: "Malicious access",
};

function Timeliness({ due, sent }: { due: string | null; sent: string | null }) {
  if (!due) return <span className="faint">—</span>;
  if (!sent) return <span className="badge b-neutral">○ Due {fmtStamp(due)}</span>;
  const late = hoursBetween(due, sent);
  return late > 0
    ? <span className="badge b-bad" title={`Due ${fmtStamp(due)}, sent ${fmtStamp(sent)}`}>▲ {late.toFixed(1)}h late</span>
    : <span className="badge b-good" title={`Due ${fmtStamp(due)}, sent ${fmtStamp(sent)}`}>✓ On time</span>;
}

const EMPTY: IncidentFactsIn = {
  critical_service: true, clients_affected: 0, clients_pct: 0, counterparts_pct: 0, transactions_pct: 0, reputational: false,
  duration_hours: 1, downtime_hours: 0, member_states: 1, data_loss: false, malicious_access: false, economic_impact_eur: 0,
};
const PRESETS: [string, IncidentFactsIn][] = [
  ["Payments outage", { ...EMPTY, clients_affected: 48000, clients_pct: 12.5, transactions_pct: 14, duration_hours: 5.5, downtime_hours: 3.5, member_states: 3, economic_impact_eur: 85000 }],
  ["Contained intrusion", { ...EMPTY, duration_hours: 9, downtime_hours: 1, data_loss: true, malicious_access: true, economic_impact_eur: 140000 }],
  ["Short outage, one threshold", { ...EMPTY, clients_pct: 4, duration_hours: 3, downtime_hours: 2.5, economic_impact_eur: 20000 }],
  ["Non-critical service", { ...EMPTY, critical_service: false, clients_pct: 25, member_states: 3, duration_hours: 30 }],
];

function localInput(d: Date) {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

function Classifier() {
  const [f, setF] = useState<IncidentFactsIn>(PRESETS[0][1]);
  const now = new Date();
  const [detected, setDetected] = useState(localInput(new Date(now.getTime() - 3 * 3600000)));
  const [classified, setClassified] = useState(localInput(now));
  const [res, setRes] = useState<DoraResult | null>(null);
  const [busy, setBusy] = useState(false);
  const num = (k: keyof IncidentFactsIn) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value === "" ? 0 : Number(e.target.value) });
  const flag = (k: keyof IncidentFactsIn) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.checked });
  const run = async (e?: FormEvent) => {
    e?.preventDefault();
    setBusy(true);
    try {
      // the times are treated as given (no zone), like the stored incident timestamps
      setRes(await api.post<DoraResult>("/api/tech/dora/classify", { ...f, detected_at: `${detected}:00`, classified_at: `${classified}:00` }));
    } catch (x: any) { toast(x.message, true); } finally { setBusy(false); }
  };
  return (
    <div className="grid split split-form">
      <Card title="Incident facts" sub="DORA criteria, Delegated Regulation (EU) 2024/1772">
        <div className="row" style={{ marginBottom: 12, gap: 6 }}>
          {PRESETS.map(([name, p]) => <button key={name} type="button" className="ghost" onClick={() => { setF(p); setRes(null); }}>{name}</button>)}
        </div>
        <form onSubmit={run} style={{ display: "grid", gap: 10 }}>
          <label className="check"><input type="checkbox" checked={f.critical_service} onChange={flag("critical_service")} />Critical services affected (a service supporting a critical or important function)</label>
          <div className="grid g2" style={{ gap: 10 }}>
            <label className="field">Clients affected<input type="number" min={0} value={f.clients_affected} onChange={num("clients_affected")} /></label>
            <label className="field">Clients of the service affected (%)<input type="number" min={0} max={100} step="0.1" value={f.clients_pct} onChange={num("clients_pct")} /></label>
            <label className="field">Financial counterparts affected (%)<input type="number" min={0} max={100} step="0.1" value={f.counterparts_pct} onChange={num("counterparts_pct")} /></label>
            <label className="field">Daily transactions affected (%)<input type="number" min={0} max={100} step="0.1" value={f.transactions_pct} onChange={num("transactions_pct")} /></label>
            <label className="field">Incident duration (hours)<input type="number" min={0} step="0.1" value={f.duration_hours} onChange={num("duration_hours")} /></label>
            <label className="field">Critical service downtime (hours)<input type="number" min={0} step="0.1" value={f.downtime_hours} onChange={num("downtime_hours")} /></label>
            <label className="field">Member States affected<input type="number" min={0} max={30} value={f.member_states} onChange={num("member_states")} /></label>
            <label className="field">Economic impact (EUR)<input type="number" min={0} step="1000" value={f.economic_impact_eur} onChange={num("economic_impact_eur")} /></label>
          </div>
          <label className="field">Detected at<input type="datetime-local" value={detected} onChange={(e) => setDetected(e.target.value)} /></label>
          <label className="field">Classified as major at<input type="datetime-local" value={classified} onChange={(e) => setClassified(e.target.value)} /></label>
          <label className="check"><input type="checkbox" checked={f.reputational} onChange={flag("reputational")} />Reputational impact (media, repeated complaints, regulatory requirement missed, client loss)</label>
          <label className="check"><input type="checkbox" checked={f.data_loss} onChange={flag("data_loss")} />Data losses (availability, authenticity, integrity or confidentiality)</label>
          <label className="check"><input type="checkbox" checked={f.malicious_access} onChange={flag("malicious_access")} />Successful, malicious, unauthorised access that may result in data losses</label>
          <div><button className="primary" type="submit" disabled={busy}>Classify incident</button></div>
        </form>
      </Card>
      <Card title="Classification">
        {!res ? <div className="faint">Enter the incident facts and choose <b>Classify incident</b>. The same engine classified the 48 incidents in the register; the static demo uses its TypeScript mirror, parity-tested against the Python engine.</div> : (
          <div style={{ display: "grid", gap: 12 }}>
            <div className={`decision ${res.major ? "d-DENIED" : res.gate_met ? "d-PENDING_APPROVAL" : "d-APPROVED"}`}>
              <div className="big">{res.major ? "▲ Major ICT-related incident" : "● Not a major incident"}</div>
              <div style={{ fontSize: 13 }}>Route: {res.route}</div>
            </div>
            <div>
              <h3 style={{ marginBottom: 6 }}>How it was decided</h3>
              <ol className="pipeline">
                <li><span className={`step-num ${res.gate_met ? "" : "bad"}`}>1</span><div><div className="step-name">Critical services affected?</div><div className="step-detail">{res.gate_met ? "Yes: the gate is met." : "No: the incident cannot be major, whatever the other criteria show."}</div></div></li>
                <li><span className="step-num">2</span><div><div className="step-name">Malicious unauthorised access that may cause data losses?</div><div className="step-detail">{res.criteria_met.includes("malicious_access") ? "Yes: major on this alone." : "No."}</div></div></li>
                <li><span className="step-num">3</span><div><div className="step-name">Materiality thresholds met ({res.criteria_met.filter((c) => c !== "malicious_access").length}; two needed)</div>
                  <div className="step-detail">{res.criteria_met.filter((c) => c !== "malicious_access").map((c) => CRITERIA[c]).join(", ") || "None"}</div></div></li>
              </ol>
            </div>
            <div>
              <h3 style={{ marginBottom: 6 }}>Reasons</h3>
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13.5 }}>{res.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
            </div>
            {res.deadlines && (
              <div>
                <h3 style={{ marginBottom: 6 }}>Reporting deadlines (Delegated Regulation (EU) 2025/301, Art. 5)</h3>
                <dl className="kv">
                  <dt>Initial notification</dt><dd>{fmtStamp(res.deadlines.initial)} <span className="faint">(4h after classification, at most 24h after detection)</span></dd>
                  <dt>Intermediate report</dt><dd>{fmtStamp(res.deadlines.intermediate)} <span className="faint">(72h after the initial notification)</span></dd>
                  <dt>Final report</dt><dd>{fmtStamp(res.deadlines.final)} <span className="faint">(one month after the intermediate report)</span></dd>
                </dl>
                <div className="faint">Credit institutions cannot use the weekend relief for the initial notification or intermediate report.</div>
              </div>
            )}
            <div className="faint">Simplified model for demonstration, not legal advice.</div>
          </div>
        )}
      </Card>
    </div>
  );
}

export default function TechResilience() {
  const { data, error } = useApi<ResiliencePayload>("/api/tech/resilience");
  const [group, setGroup] = useState<Group | "ALL">("ALL");
  const [tab, setTab] = useState("Functions and tests");
  const [inc, setInc] = useState<IctIncident | null>(null);
  const [cls, setCls] = useState("");
  const mobile = useIsMobile();
  const d = useMemo(() => {
    if (!data) return null;
    const by = <T extends { governance_group: Group }>(xs: T[]) => xs.filter((x) => group === "ALL" || x.governance_group === group);
    return { functions: by(data.functions), tests: by(data.tests), incidents: by(data.incidents), providers: by(data.providers) };
  }, [data, group]);
  if (error) return <ErrorBox error={error} />;
  if (!d) return <Loading what="resilience" />;
  const majors = d.incidents.filter((i) => i.classification === "Major");
  const crit = d.providers.filter((p) => p.supports_critical);
  const incidents = d.incidents.filter((i) => !cls || i.classification === cls);

  return (
    <>
      <PageHead title="Operational resilience"
        desc="Critical or important functions (DORA) and important business services (Central Bank of Ireland guidance) with impact tolerances and scenario tests; the ICT incident register classified with the DORA criteria and checked against the reporting deadlines; and the ICT third-party register with exit plan testing."
        actions={<GroupSwitch value={group} onChange={setGroup} all />} />
      <div className="grid g6">
        <Kpi label="Critical or important functions" value={d.functions.length} hint="With approved impact tolerances" />
        <Kpi label="Scenario tests" value={d.tests.length} hint={`${d.tests.filter((t) => !t.within_tolerance).length} outside tolerance`} />
        <Kpi label="ICT-related incidents" value={d.incidents.length} hint={`${majors.length} major under DORA`} />
        <Kpi label="Late notifications" value={majors.filter((i) => i.initial_on_time === false).length} hint="Initial notification after the deadline" />
        <Kpi label="Exit plans tested" value={`${crit.filter((p) => p.exit_status === "Tested").length}/${crit.length}`} hint="Critical providers, last 12 months" />
        <Kpi label="No exit plan" value={crit.filter((p) => p.exit_status === "No exit plan").length} hint="Critical providers" />
      </div>
      <div className="mt"><Tabs tabs={["Functions and tests", "ICT incidents", "ICT third parties", "DORA classifier"]} value={tab} onChange={setTab} /></div>

      {tab === "Functions and tests" && (
        <>
          <Card title="Scenario tests against impact tolerance" sub="recovery time as a share of each function's tolerance">
            <Chart height={300} data={[{
              type: "bar", x: d.tests.map((t) => t.test_ref.replace(/^RT-\d{4}-/, "")), y: d.tests.map((t) => (100 * t.recovery_hours) / t.tolerance_hours),
              marker: { color: d.tests.map((t) => (t.within_tolerance ? SERIES[0] : RAG_COLOR.Red)) },
              customdata: d.tests.map((t) => [t.function_name, t.recovery_hours, t.tolerance_hours, t.scenario, t.test_date, t.test_ref]),
              hovertemplate: "<b>%{customdata[5]}</b> %{customdata[4]}<br>%{customdata[0]}<br>%{customdata[3]}<br>Recovered in %{customdata[1]}h of %{customdata[2]}h (%{y:.0f}%)<extra></extra>",
            }]} layout={{ margin: { l: 50, r: 10, t: 6, b: 44 }, xaxis: { title: { text: "Scenario test, in date order" }, tickangle: 0, tickfont: { size: mobile ? 9 : 11 } }, yaxis: { title: { text: "Recovery, % of tolerance" }, rangemode: "tozero" },
              shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 100, y1: 100, line: { color: RAG_COLOR.Red, dash: "dash", width: 1.5 } }],
              annotations: [{ xref: "paper", x: 1, y: 100, text: "Impact tolerance", showarrow: false, xanchor: "right", yanchor: "bottom", font: { size: 11, color: "#a3191a" } }] }} />
            <div className="faint">Red bars recovered after the tolerance; each needs a remediation action within 10 days (record check RC-19).</div>
          </Card>
          <div className="grid g2 mt">
            <Card title="Critical or important functions">
              <DataTable rows={d.functions.map((f) => ({ ...f, id: f.code }))} cols={[
                { key: "code", label: "Function", render: (f) => <div className="cell-wide"><span className="mono faint">{f.code}</span><div>{f.name}</div><div className="faint">{f.supporting_services.join(", ")}</div></div> },
                { key: "impact_tolerance_hours", label: "Tolerance", num: true, render: (f) => `${f.impact_tolerance_hours}h` },
                { key: "last_test", label: "Last test", render: (f) => (f.last_test ? <span>{fmtDate(f.last_test.test_date)}<div className="faint">{f.last_test.recovery_hours}h · {f.last_test.within_tolerance ? "within" : "outside"}</div></span> : "—") },
                { key: "breaches", label: "Breaches", num: true, render: (f) => <span style={{ color: f.breaches ? "#a3191a" : undefined }}>{f.breaches}</span> },
                { key: "owner", label: "Owner" },
              ]} />
            </Card>
            <Card title="Scenario tests">
              <DataTable rows={[...d.tests].reverse().map((t) => ({ ...t, id: t.test_ref }))} cols={[
                { key: "test_ref", label: "Test", render: (t) => <><span className="mono">{t.test_ref}</span><div className="faint">{fmtDate(t.test_date)}</div></> },
                { key: "function_name", label: "Function and scenario", render: (t) => <div className="cell-wide">{t.function_name}<div className="faint">{t.test_type}: {t.scenario}</div></div> },
                { key: "recovery_hours", label: "Recovery", num: true, render: (t) => `${t.recovery_hours}h / ${t.tolerance_hours}h` },
                { key: "within_tolerance", label: "Result", render: (t) => (t.within_tolerance ? <span className="badge b-good">✓ Within</span> :
                  <span className="badge b-bad">▲ Outside{t.actions.length ? ` · ${t.actions.join(", ")}` : " · no action"}</span>) },
              ]} />
            </Card>
          </div>
        </>
      )}

      {tab === "ICT incidents" && (
        <Card title="ICT incident register" right={<select value={cls} onChange={(e) => setCls(e.target.value)} aria-label="Classification"><option value="">All incidents</option><option>Major</option><option>Not major</option></select>}>
          <DataTable<IctIncident> rows={incidents} onRow={setInc} selectedId={inc?.id} cols={[
            { key: "incident_ref", label: "Incident", render: (i) => <><span className="mono">{i.incident_ref}</span><div className="faint">{fmtStamp(i.detected_at)}</div></> },
            { key: "title", label: "What happened", render: (i) => <div className="cell-wide">{i.title}<div className="faint">{i.legal_entity}{i.function_code ? `, ${i.function_code}` : ""}; {i.root_cause.toLowerCase()}</div></div> },
            { key: "critical_service", label: "Critical service", render: (i) => (i.critical_service ? <span className="badge b-blue">● Yes</span> : <span className="faint">No</span>) },
            { key: "classification", label: "DORA", render: (i) => <Status s={i.classification} /> },
            { key: "criteria_met", label: "Criteria met", render: (i) => <span className="faint">{i.criteria_met.map((c) => CRITERIA[c] ?? c).join(", ") || "—"}</span> },
            { key: "initial", label: "Initial notification", render: (i) => <Timeliness due={i.initial_due} sent={i.initial_sent} />, sort: (i) => (i.initial_on_time === false ? 0 : 1) },
            { key: "duration_hours", label: "Duration", num: true, render: (i) => `${i.duration_hours}h` },
          ]} />
          <div className="faint" style={{ marginTop: 8 }}>An incident is major when it affects critical services and either involves a malicious unauthorised access that may cause data losses, or meets two or more materiality thresholds.</div>
        </Card>
      )}

      {tab === "ICT third parties" && (
        <Card title="ICT third-party register" sub="register of information, simplified">
          <DataTable<IctProvider & { id: string }> rows={d.providers.map((p) => ({ ...p, id: p.code }))} cols={[
            { key: "code", label: "Arrangement", render: (p) => <div className="cell-wide"><span className="mono faint">{p.code}</span> <b>{p.name}</b><div className="faint">{p.service}</div></div> },
            { key: "provider_type", label: "Type", render: (p) => <>{p.provider_type}{p.intra_group && <div className="faint">intra-group</div>}</> },
            { key: "governance_group", label: "Group" },
            { key: "supports_critical", label: "Critical", render: (p) => (p.supports_critical ? <span className="badge b-blue" title={p.functions.join(", ")}>● {p.functions.length} functions</span> : <span className="faint">No</span>) },
            { key: "data_locations", label: "Data in", render: (p) => p.data_locations.join(", ") },
            { key: "substitutability", label: "Substitutability" },
            { key: "exit_status", label: "Exit plan", render: (p) => <><span>{<Status s={p.exit_status} />}</span>{p.exit_plan_tested_at && <div className="faint">tested {fmtDate(p.exit_plan_tested_at)}</div>}</> },
            { key: "contract_end", label: "Contract end", render: (p) => fmtDate(p.contract_end) },
            { key: "risk_rating", label: "Risk" },
          ]} />
          <div className="faint" style={{ marginTop: 8 }}>Providers supporting critical or important functions need an exit plan tested in the last 12 months (record check RC-20).</div>
        </Card>
      )}

      {tab === "DORA classifier" && <Classifier />}

      {inc && (
        <Drawer title={`${inc.incident_ref} · ${inc.title}`} sub={`${GROUP_LABEL[inc.governance_group]} · ${inc.legal_entity} · detected ${fmtStamp(inc.detected_at)}`} onClose={() => setInc(null)}>
          <div className="row" style={{ marginBottom: 12 }}>
            <Status s={inc.classification} />
            {inc.critical_service && <span className="badge b-blue">● Critical service</span>}
            {inc.criteria_met.map((c) => <span key={c} className="badge b-neutral">{CRITERIA[c] ?? c}</span>)}
          </div>
          <dl className="kv">
            <dt>Function</dt><dd>{inc.function_code ?? "—"}</dd>
            <dt>Clients</dt><dd>{inc.clients_affected.toLocaleString("en-IE")} ({inc.clients_pct}% of the service); counterparts {inc.counterparts_pct}%; transactions {inc.transactions_pct}%</dd>
            <dt>Duration</dt><dd>{inc.duration_hours}h; critical service downtime {inc.downtime_hours}h</dd>
            <dt>Spread</dt><dd>{inc.member_states} Member State{inc.member_states === 1 ? "" : "s"}</dd>
            <dt>Data and access</dt><dd>{inc.data_loss ? "Data losses" : "No data losses"}; {inc.malicious_access ? "malicious unauthorised access" : "no malicious access"}</dd>
            <dt>Reputational impact</dt><dd>{inc.reputational ? "Yes" : "No"}</dd>
            <dt>Economic impact</dt><dd>EUR {Math.round(inc.economic_impact_eur).toLocaleString("en-IE")}</dd>
            <dt>Root cause</dt><dd>{inc.root_cause}</dd>
            <dt>Classified</dt><dd>{fmtStamp(inc.classified_at)}; resolved {fmtStamp(inc.resolved_at)}</dd>
          </dl>
          {inc.classification === "Major" && (
            <>
              <h3 className="mt" style={{ marginBottom: 8 }}>Reporting to the competent authority</h3>
              <div className="table-wrap" style={{ maxHeight: "none" }}>
                <table>
                  <thead><tr><th>Report</th><th>Due</th><th>Sent</th><th>Result</th></tr></thead>
                  <tbody>
                    {([["Initial notification", inc.initial_due, inc.initial_sent], ["Intermediate report", inc.intermediate_due, inc.intermediate_sent], ["Final report", inc.final_due, inc.final_sent]] as const).map(([n, due, sent]) => (
                      <tr key={n}><td>{n}</td><td>{fmtStamp(due)}</td><td>{fmtStamp(sent)}</td><td><Timeliness due={due} sent={sent} /></td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="faint" style={{ marginTop: 6 }}>Initial within 4h of classification (and 24h of detection), intermediate within 72h, final within one month.</div>
            </>
          )}
        </Drawer>
      )}
    </>
  );
}
