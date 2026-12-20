import { useMemo, useState } from "react";
import { api, getSession } from "../api";
import { Chart, SERIES } from "../components/Chart";
import { GROUP_LABEL, Spark } from "../components/tech";
import { Card, DataTable, Drawer, ErrorBox, fmtDate, Kpi, Loading, PageHead, Sev, toast, uniq, useApi } from "../components/ui";
import type { RecordCheckRow, RecordChecksPayload } from "../types";

export default function TechRecordChecks() {
  const { data, error, reload } = useApi<RecordChecksPayload>("/api/tech/record-checks");
  const [open, setOpen] = useState<RecordCheckRow | null>(null);
  const [area, setArea] = useState("");
  const [busy, setBusy] = useState(false);
  const canWrite = getSession()?.role !== "auditor";
  const rows = useMemo(() => (data?.checks ?? []).filter((c) => !area || c.area === area).map((c) => ({ ...c, id: c.code })), [data, area]);
  if (error) return <ErrorBox error={error} />;
  if (!data) return <Loading what="record checks" />;
  const last = data.runs.at(-1);

  const run = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ as_of: string; checks: number; records_tested: number; exceptions: number; follow_ups_created: number; pass_rate: number; demo?: boolean }>("/api/tech/record-checks/run", {});
      toast(r.demo ? `Showing the latest stored run (${fmtDate(r.as_of)}): ${r.exceptions} exceptions in ${r.records_tested} records. The static demo can't run checks.`
        : `Checks run as of ${fmtDate(r.as_of)}: ${r.exceptions} exceptions in ${r.records_tested} records, ${r.follow_ups_created} new follow-ups`);
      reload();
    } catch (e: any) { toast(e.message, true); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHead title="Record checks"
        desc="21 automated checks on the governance records themselves, from pack timeliness to DORA reporting deadlines. Each new exception opens a follow-up action, which closes when the check passes."
        actions={canWrite ? <button className="primary" disabled={busy} onClick={run}>{busy ? "Running…" : "Run checks now"}</button> : undefined} />
      <div className="grid g6">
        <Kpi label="Checks" value={data.checks.length} hint={`Run monthly; last ${last ? fmtDate(last.as_of) : "—"}`} />
        <Kpi label="Records tested" value={last?.population ?? 0} hint="In the latest run" />
        <Kpi label="Exceptions" value={last?.exceptions ?? 0} hint="Discrepancies found" />
        <Kpi label="Pass rate" value={last?.pass_rate.toFixed(1) ?? "—"} unit="%" />
        <Kpi label="Follow-ups raised" value={data.runs.reduce((s, r) => s + (r.actions_created ?? 0), 0)} hint={`over ${data.runs.length} runs`} />
        <Kpi label="Follow-ups open" value={data.open_follow_ups} hint="In the action log" />
      </div>

      <Card className="mt" title="Monthly runs" sub="every record tested, split into passed and exceptions">
        <Chart height={270} label={`Records tested at each monthly run, split into passed and exceptions; latest pass rate ${last?.pass_rate ?? "—"}%`} data={[
          { type: "bar", name: "Passed", x: data.runs.map((r) => r.as_of), y: data.runs.map((r) => r.population - r.exceptions), marker: { color: SERIES[0] },
            customdata: data.runs.map((r) => [r.pass_rate, r.population]), hovertemplate: "%{x}: %{y} of %{customdata[1]} records passed (%{customdata[0]:.1f}%)<extra></extra>" },
          { type: "bar", name: "Exceptions", x: data.runs.map((r) => r.as_of), y: data.runs.map((r) => r.exceptions), marker: { color: "#f2a600" },
            text: data.runs.map((r) => `${r.pass_rate.toFixed(0)}%`), textposition: "outside", cliponaxis: false,
            customdata: data.runs.map((r) => r.actions_created ?? 0), hovertemplate: "%{x}: %{y} exceptions, %{customdata} follow-ups raised<extra></extra>" },
        ]} layout={{ barmode: "stack", showlegend: true, legend: { orientation: "h", y: -0.2 }, yaxis: { title: { text: "Records tested" } }, margin: { l: 54, r: 10, t: 16, b: 50 } }} />
        <div className="faint">The label on each bar is the pass rate. More records are tested as the year's meetings, actions, KPI submissions and reports accumulate.</div>
      </Card>

      <Card className="mt" title="Checks" right={<select value={area} onChange={(e) => setArea(e.target.value)} aria-label="Area"><option value="">All areas</option>{uniq(data.checks.map((c) => c.area)).map((a) => <option key={a}>{a}</option>)}</select>}>
        <DataTable rows={rows} onRow={(r) => setOpen(r)} selectedId={open?.code} maxRows={100} cols={[
          { key: "code", label: "Check", render: (c) => <div className="cell-wide"><span className="mono faint">{c.code}</span><div>{c.name}</div></div> },
          { key: "area", label: "Area" },
          { key: "severity", label: "Severity", render: (c) => <Sev s={c.severity} />, sort: (c) => ["Low", "Medium", "High", "Critical"].indexOf(c.severity) },
          { key: "population", label: "Tested", num: true, sort: (c) => c.latest?.population ?? 0, render: (c) => String(c.latest?.population ?? 0) },
          { key: "exceptions", label: "Exceptions", num: true, sort: (c) => c.latest?.exceptions ?? 0, render: (c) => (
            <span style={{ color: c.latest?.exceptions ? "#a3191a" : undefined, fontWeight: c.latest?.exceptions ? 650 : undefined }}>{c.latest?.exceptions ?? 0}</span>) },
          { key: "pass_rate", label: "Pass rate", num: true, sort: (c) => c.latest?.pass_rate ?? 100, render: (c) => `${c.latest?.pass_rate.toFixed(1) ?? "—"}%` },
          { key: "trend", label: "Trend", render: (c) => <Spark values={c.history.map((h) => h.pass_rate)} width={96} height={26} label={`${c.code} pass rate trend`} /> },
        ]} />
      </Card>

      {open && (
        <Drawer title={`${open.code} · ${open.name}`} sub={`${open.area} · severity ${open.severity}`} onClose={() => setOpen(null)}>
          <dl className="kv">
            <dt>Rule</dt><dd>{open.description}</dd>
            <dt>Follow-up</dt><dd>{open.follow_up}</dd>
            {open.latest && <><dt>Latest run</dt><dd>{fmtDate(open.latest.as_of)}: {open.latest.exceptions} of {open.latest.population} records ({open.latest.pass_rate}% pass), {open.latest.actions_created} new follow-ups</dd></>}
          </dl>
          <h3 className="mt" style={{ marginBottom: 8 }}>Exceptions in the latest run ({open.latest?.evidence.length ?? 0})</h3>
          {open.latest?.evidence.length ? (
            <div className="table-wrap" style={{ maxHeight: "none" }}>
              <table>
                <thead><tr><th>Record</th><th>Group</th><th>Finding</th></tr></thead>
                <tbody>{open.latest.evidence.map((e) => (
                  <tr key={e.key}><td className="mono">{e.ref}</td><td>{GROUP_LABEL[e.group] ?? e.group}</td><td>{e.reason}</td></tr>
                ))}</tbody>
              </table>
            </div>
          ) : <div className="notice ok">✓ No exceptions: every record passed.</div>}
          <h3 className="mt" style={{ marginBottom: 8 }}>History</h3>
          <div className="table-wrap" style={{ maxHeight: "none" }}>
            <table>
              <thead><tr><th>Run</th><th className="num">Tested</th><th className="num">Exceptions</th><th className="num">Pass rate</th></tr></thead>
              <tbody>{[...open.history].reverse().map((h) => (
                <tr key={h.as_of}><td>{fmtDate(h.as_of)}</td><td className="num">{h.population}</td><td className="num" style={{ color: h.exceptions ? "#a3191a" : undefined }}>{h.exceptions}</td><td className="num">{h.pass_rate}%</td></tr>
              ))}</tbody>
            </table>
          </div>
        </Drawer>
      )}
    </>
  );
}
