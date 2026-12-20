"""Technology governance documents: meeting packs, minutes, board papers and the governance workbook.

Every document is generated from the platform's own records AS OF a date: a meeting pack shows what the
forum saw on the day the pack was issued (KPIs submitted by then, actions open then, the latest
record-check run before then), so re-generating an old pack reproduces it. Documents are self-contained
HTML with A4 print CSS and inline SVG (no external scripts or fonts), plus an Excel workbook.
"""
from __future__ import annotations

import html
import io
import re
from datetime import date, datetime, timedelta, timezone

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ForumMeeting, GovernanceForum, KpiDefinition, KpiValue, RecordCheck, RecordCheckResult
from . import techgov as T

FOOTER = "Synthetic data for portfolio demonstration. Not real institution data."
INK, INK2, SIGNAL, GRID = "#14213d", "#4a5872", "#2f5bea", "#e3e7ee"
RAG_COLOR = {"Green": "#0aac23", "Amber": "#fbb315", "Red": "#dc3c3d"}
BOARD_FORUM = {"SE": "SE-MB", "IE": "IE-BOARD"}
CRITERIA_SHORT = {"clients": "Clients", "reputational": "Reputational", "duration": "Duration", "geographic": "Geographical spread",
                  "data_loss": "Data losses", "economic": "Economic impact", "malicious_access": "Malicious access"}
_RESTATED = re.compile(r"\s*Restated on (\d{4}-\d{2}-\d{2}): the pack reported (-?\d+(?:\.\d+)?)\.?")

CSS = """
@page { size: A4; margin: 15mm 14mm 16mm; }
* { box-sizing: border-box; }
html { background: #fff; }
body { margin: 0; color: #14213d; font: 10pt/1.45 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
       -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.doc { max-width: 182mm; margin: 0 auto; padding: 10mm 0 6mm; }
h1 { font-size: 19pt; line-height: 1.2; margin: 0 0 4pt; }
h2 { font-size: 13pt; margin: 16pt 0 6pt; padding-bottom: 3pt; border-bottom: 2px solid #2f5bea; }
h3 { font-size: 10.5pt; margin: 10pt 0 4pt; }
p { margin: 3pt 0 6pt; }
.eyebrow { text-transform: uppercase; letter-spacing: .08em; font-size: 8pt; color: #2f5bea; font-weight: 700; }
.cover { border-left: 6px solid #2f5bea; background: #f3f6fd; padding: 9mm 8mm; margin-bottom: 8mm; }
.meta { display: grid; grid-template-columns: 36mm 1fr; gap: 2pt 8pt; margin: 8pt 0 0; font-size: 9.5pt; }
.meta dt { color: #4a5872; } .meta dd { margin: 0; font-weight: 600; }
.banner { border: 1px solid #fbb315; background: #fff6dc; padding: 6pt 10pt; font-weight: 700; margin: 0 0 8pt; }
.section { break-before: page; page-break-before: always; }
table { width: 100%; border-collapse: collapse; margin: 4pt 0 8pt; font-size: 8.6pt; }
thead { display: table-header-group; }
th { background: #14213d; color: #fff; text-align: left; padding: 4pt 5pt; font-weight: 600; vertical-align: bottom; }
td { padding: 3.5pt 5pt; border-bottom: 1px solid #e3e7ee; vertical-align: top; }
tr { break-inside: avoid; page-break-inside: avoid; }
tr.total td { font-weight: 700; border-top: 1.5px solid #14213d; }
.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.nowrap { white-space: nowrap; }
.rag { display: inline-block; padding: 1pt 6pt; border-radius: 7pt; font-weight: 700; font-size: 8pt; color: #fff; white-space: nowrap; }
.rag-Amber { color: #14213d; }
.flag { color: #a3191a; font-weight: 700; }
.ok { color: #08751a; font-weight: 600; }
.muted { color: #4a5872; }
.mono { font-family: ui-monospace, "SF Mono", Consolas, monospace; font-size: 8.2pt; white-space: nowrap; }
.small { font-size: 7.8pt; }
.tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 5pt; margin: 6pt 0 10pt; }
.tile { border: 1px solid #e3e7ee; border-radius: 6pt; padding: 6pt 8pt; break-inside: avoid; }
.tile .v { font-size: 15pt; font-weight: 700; line-height: 1.15; } .tile .k { font-size: 8pt; color: #4a5872; }
ul { margin: 3pt 0 8pt 14pt; padding: 0; } li { margin: 0 0 3pt; }
.decision { border: 1px solid #e3e7ee; border-left: 4px solid #2f5bea; padding: 5pt 8pt; margin: 0 0 6pt; break-inside: avoid; }
.legend { font-size: 8pt; color: #4a5872; }
footer { margin-top: 14pt; padding-top: 5pt; border-top: 1px solid #e3e7ee; font-size: 7.8pt; color: #4a5872; }
@media screen { body { background: #eef1f6; } .doc { max-width: 210mm; background: #fff; padding: 12mm 14mm; margin: 8mm auto; box-shadow: 0 2px 14px rgba(20,33,61,.12); } }
"""


# ------------------------------------------------------------------ formatting helpers
def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def _as_date(v) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def fdate(v) -> str:
    d = _as_date(v)
    return d.strftime("%d %b %Y") if d else "—"


def fdt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, str):
        v = datetime.fromisoformat(v)
    return v.strftime("%d %b %Y %H:%M")


def fnum(v, unit: str = "") -> str:
    if v is None:
        return "—"
    if unit == "%":
        return f"{v:.2f}".rstrip("0").rstrip(".") + "%"
    if unit == "hours":
        return f"{v:g}h"
    return f"{v:g}"


def money(k: float | None) -> str:
    if k is None:
        return "—"
    return f"EUR {k / 1000:,.2f}m" if abs(k) >= 1000 else f"EUR {k:,.0f}k"


def rag(r: str | None) -> str:
    if not r:
        return '<span class="muted">n/a</span>'
    return f'<span class="rag rag-{esc(r)}" style="background:{RAG_COLOR.get(r, INK2)}">{esc(r)}</span>'


def flag(on: bool, yes: str, no: str = "") -> str:
    return f'<span class="flag">{esc(yes)}</span>' if on else (f'<span class="ok">{esc(no)}</span>' if no else "")


def table(headers: list, rows: list[list[str]], empty: str = "None.", total: list[str] | None = None) -> str:
    """headers: labels, or (label, css class). Row cells are already-escaped HTML."""
    if not rows:
        return f'<p class="muted">{esc(empty)}</p>'
    hs = [(h, "") if isinstance(h, str) else h for h in headers]
    head = "".join(f'<th class="{c}">{esc(h)}</th>' for h, c in hs)
    body = "".join("<tr>" + "".join(f'<td class="{hs[i][1]}">{cell}</td>' for i, cell in enumerate(r)) + "</tr>" for r in rows)
    if total:
        body += '<tr class="total">' + "".join(f'<td class="{hs[i][1]}">{cell}</td>' for i, cell in enumerate(total)) + "</tr>"
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def tiles(items: list[tuple[str, str]]) -> str:
    return '<div class="tiles">' + "".join(f'<div class="tile"><div class="v">{v}</div><div class="k">{esc(k)}</div></div>'
                                           for k, v in items) + "</div>"


def sparkline(points: list[tuple[float, str]], w: int = 92, h: int = 22) -> str:
    """Inline SVG trend of (value, RAG) points; the last point is coloured by its RAG status."""
    vals = [v for v, _ in points]
    if len(vals) < 2:
        return '<span class="muted">—</span>'
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1.0
    xs = [3 + i * (w - 6) / (len(vals) - 1) for i in range(len(vals))]
    ys = [h - 3 - (v - lo) / span * (h - 6) for v in vals]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys, strict=True))
    last = points[-1][1]
    title = esc(" → ".join(f"{v:g}" for v in vals))
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Trend {title}"><title>{title}</title>'
            f'<polyline points="{path}" fill="none" stroke="{SIGNAL}" stroke-width="1.6" stroke-linejoin="round"/>'
            f'<circle cx="{xs[-1]:.1f}" cy="{ys[-1]:.1f}" r="2.8" fill="{RAG_COLOR.get(last, INK2)}"/></svg>')


def bars(items: list[tuple[str, float, str]], w: int = 520, row: int = 18, unit: str = "") -> str:
    """Horizontal bar chart as inline SVG: (label, value, colour)."""
    if not items:
        return ""
    top = max(v for _, v, _ in items) or 1
    label_w, h = 190, row * len(items) + 4
    parts = [f'<svg width="100%" viewBox="0 0 {w} {h}" role="img" aria-label="Bar chart">']
    for i, (label, v, color) in enumerate(items):
        y = 2 + i * row
        bw = max(1.5, (w - label_w - 60) * v / top)
        parts.append(f'<text x="{label_w - 6}" y="{y + row * 0.68:.1f}" text-anchor="end" font-size="10" fill="{INK}">{esc(label)}</text>'
                     f'<rect x="{label_w}" y="{y + 3}" width="{bw:.1f}" height="{row - 6}" rx="2" fill="{color}"/>'
                     f'<text x="{label_w + bw + 5:.1f}" y="{y + row * 0.68:.1f}" font-size="10" fill="{INK}">{esc(fnum(v, unit))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def document(title: str, body: str, banner: str | None = None) -> str:
    ban = f'<div class="banner">{esc(banner)}</div>' if banner else ""
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{esc(title)}</title><style>{CSS}</style></head><body><main class=\"doc\">{ban}{body}"
            f"<footer>{esc(FOOTER)} Generated by EMEA Guard on {datetime.now(timezone.utc).replace(tzinfo=None):%d %b %Y %H:%M} UTC.</footer></main></body></html>")


# ------------------------------------------------------------------ shared data
class _Ctx:
    def __init__(self, db: Session):
        self.db = db
        self.snap = T.load_snapshot(db)
        self.people = self.snap.people
        self.forums = self.snap.forum_by_id

    def name(self, pid) -> str:
        p = self.people.get(pid)
        return p.name if p else "Unassigned"

    def title(self, pid) -> str:
        p = self.people.get(pid)
        return p.title if p else ""


def kpi_value_as_of(k: KpiDefinition, v: KpiValue, as_of: date) -> tuple[float, str, str]:
    """The value the forum saw on a date: a later restatement is undone using the note it left in the comment."""
    m = _RESTATED.search(v.comment or "")
    if m and date.fromisoformat(m.group(1)) > as_of:
        old = float(m.group(2))
        return old, T.rag_for(k, old), _RESTATED.sub("", v.comment or "").strip()
    return v.value, v.rag, v.comment or ""


def latest_kpi_period(c: _Ctx, group: str, as_of: date) -> str | None:
    """The latest month whose submission deadline had passed by the date (earlier months are complete)."""
    ps = [v.period for v in c.snap.kpi_values if v.governance_group == group and v.submitted_at <= as_of
          and T.kpi_deadline(v.period) <= as_of]
    return max(ps) if ps else None


def scorecard_rows(c: _Ctx, group: str, as_of: date) -> tuple[str | None, list[dict]]:
    period = latest_kpi_period(c, group, as_of)
    if not period:
        return None, []
    rows = []
    for k in c.snap.kpis:
        hist = []
        for p in T.periods_between(T.prev_period(period, 5), period):
            v = c.snap.values.get((k.id, group, p))
            if v and v.submitted_at <= as_of:
                val, r, _ = kpi_value_as_of(k, v, as_of)
                hist.append((val, r))
        cur = c.snap.values.get((k.id, group, period))
        cur = cur if cur and cur.submitted_at <= as_of else None
        prev = c.snap.values.get((k.id, group, T.prev_period(period)))
        prev = prev if prev and prev.submitted_at <= as_of else None
        val = r = comment = None
        if cur:
            val, r, comment = kpi_value_as_of(k, cur, as_of)
        rows.append({"kpi": k, "value": val, "rag": r, "comment": comment,
                     "prev": kpi_value_as_of(k, prev, as_of)[0] if prev else None, "hist": hist,
                     "late": bool(cur and cur.submitted_at > T.kpi_deadline(period))})
    return period, rows


def threshold_text(k: KpiDefinition) -> str:
    u = k.unit
    if k.direction == "higher":
        return f"Green ≥ {fnum(k.green, u)}; Amber ≥ {fnum(k.amber, u)}"
    return f"Green ≤ {fnum(k.green, u)}; Amber ≤ {fnum(k.amber, u)}"


def scorecard_html(c: _Ctx, group: str, as_of: date, compact: bool = False) -> str:
    period, rows = scorecard_rows(c, group, as_of)
    if not period:
        return '<p class="muted">No KPI submissions were available on this date.</p>'
    counts = {x: sum(1 for r in rows if r["rag"] == x) for x in ("Green", "Amber", "Red")}
    missing = [r["kpi"].code for r in rows if r["value"] is None]
    out = [f"<p>Reporting period <b>{esc(period)}</b>: {counts['Green']} {rag('Green')} {counts['Amber']} {rag('Amber')} "
           f"{counts['Red']} {rag('Red')}" + (f"; not submitted: {esc(', '.join(missing))}" if missing else "") + ".</p>"]
    body = []
    for r in rows:
        k = r["kpi"]
        cells = [f'<span class="mono">{esc(k.code)}</span>', esc(k.name) + (' <span class="muted">(derived)</span>' if k.derived else ""),
                 (f'<span class="num">{esc(fnum(r["value"], k.unit))}</span>' if r["value"] is not None else flag(True, "Not submitted"))
                 + (' <span class="flag">late</span>' if r["late"] else ""),
                 esc(fnum(r["prev"], k.unit)), rag(r["rag"])]
        if not compact:
            cells += [esc(threshold_text(k)), sparkline(r["hist"]),
                      esc(r["comment"]) if r["rag"] in ("Amber", "Red") and r["comment"] else ""]
        body.append(cells)
    headers = ["KPI", "Measure", ("Value", "num"), ("Prior month", "num"), "RAG"]
    if not compact:
        headers += ["Target thresholds", "6-month trend", "Owner commentary"]
    out.append(table(headers, body))
    if not compact:
        out.append('<p class="legend">Derived KPIs are recomputed from the platform\'s records by record check RC-12. '
                   "The trend dot carries the month's RAG colour.</p>")
    return "".join(out)


def forum_actions(c: _Ctx, f: GovernanceForum, as_of: date) -> list:
    mids = {m.id for m in c.snap.meetings if m.forum_id == f.id}
    return [a for a in c.snap.actions if a.raised_at <= as_of and (
        a.meeting_id in mids or (a.escalated_to_forum_id == f.id and a.escalated_at and a.escalated_at <= as_of))]


def action_table(c: _Ctx, acts: list, as_of: date, limit: int = 30) -> str:
    acts = sorted(acts, key=lambda a: (-T.days_overdue_as_of(a, as_of), T.due_as_of(a, as_of) or date.max, a.id))[:limit]
    rows = []
    for a in acts:
        over = T.days_overdue_as_of(a, as_of)
        esc_to = c.forums[a.escalated_to_forum_id].code if T.escalated_as_of(a, as_of) and a.escalated_to_forum_id else ""
        rows.append([f'<span class="mono">{esc(a.action_ref)}</span>', esc(a.title), esc(c.name(a.owner_id)), esc(a.priority),
                     f'<span class="nowrap">{esc(fdate(T.due_as_of(a, as_of)))}</span>',
                     flag(over > 0, f"Overdue {over}d", "On track") + (f' <span class="muted">escalated to {esc(esc_to)}</span>' if esc_to else "")])
    return table(["Action", "Title", "Owner", "Priority", "Due", "Status on pack date"], rows, empty="No open actions.")


def actions_section(c: _Ctx, f: GovernanceForum, prev: ForumMeeting | None, as_of: date) -> str:
    acts = forum_actions(c, f, as_of)
    open_ = [a for a in acts if T.is_open_as_of(a, as_of)]
    overdue = [a for a in open_ if T.days_overdue_as_of(a, as_of) > 0]
    escalated = [a for a in open_ if T.escalated_as_of(a, as_of)]
    since = prev.meeting_date if prev else date(as_of.year, 1, 1)
    closed = [a for a in acts if a.closed_at and since < a.closed_at <= as_of]
    out = [tiles([("Open actions", str(len(open_))), ("Overdue", str(len(overdue))), ("Escalated (open)", str(len(escalated))),
                  ("Closed since last meeting", str(len(closed)))])]
    out.append("<h3>Open actions</h3>" + action_table(c, open_, as_of))
    if closed:
        rows = [[f'<span class="mono">{esc(a.action_ref)}</span>', esc(a.title), esc(c.name(a.owner_id)), esc(fdate(a.closed_at)),
                 esc(a.closure_evidence) if (a.closure_evidence or "").strip() else flag(True, "No closure evidence")]
                for a in sorted(closed, key=lambda a: a.closed_at)[:25]]
        out.append("<h3>Closed since the last meeting</h3>" + table(["Action", "Title", "Owner", "Closed", "Evidence"], rows))
    return "".join(out)


def portfolio_section(c: _Ctx, group: str, as_of: date) -> str:
    rows, tb, tf, ta, tl = [], 0.0, 0.0, 0.0, 0.0
    reds = []
    for p in c.snap.projects:
        if p.governance_group != group:
            continue
        r = T.latest_report(p, as_of)
        if not r:
            continue
        ledger = T.ledger_to(p, r.period)
        var = (r.actuals_to_date_k - ledger) / ledger if ledger else 0.0
        tb, tf, ta, tl = tb + p.budget_k, tf + r.forecast_k, ta + r.actuals_to_date_k, tl + ledger
        if r.rag_overall == "Red":
            reds.append(f"{p.code} {p.name}")
        rows.append([f'<span class="mono">{esc(p.code)}</span><br>{esc(p.name)}<div class="muted small">{esc(r.period)} report · lead {esc(c.name(p.tech_lead_id))}</div>',
                     rag(r.rag_overall) + f'<div class="muted small">Schedule {esc(r.rag_schedule)}<br>Budget {esc(r.rag_budget)}</div>',
                     esc(money(p.budget_k)), esc(money(r.forecast_k)), esc(money(r.actuals_to_date_k)),
                     esc(money(ledger)) + (f'<br>{flag(True, f"Recon {100 * var:+.1f}%")}' if abs(var) > 0.05 else ""),
                     f"{r.percent_complete}%", f'<span class="nowrap">{esc(fdate(r.forecast_end))}</span>'])
    if not rows:
        return '<p class="muted">No project status reports were available on this date.</p>'
    total = ["<b>Portfolio</b>", "", esc(money(tb)), esc(money(tf)), esc(money(ta)), esc(money(tl)), "", ""]
    lead = (f"<p>Forecast at completion {esc(money(tf))} against approved budgets of {esc(money(tb))} "
            f"(<b>{100 * (tf - tb) / tb:+.1f}%</b>)." + (f" Red: {esc('; '.join(reds))}." if reds else " No project is Red.") +
            " Actuals are reconciled to the Finance ledger; differences above 5% are flagged.</p>")
    return lead + table(["Project", "Status", ("Budget", "num"), ("Forecast", "num"), ("Reported actuals", "num"),
                         ("Finance ledger", "num"), ("Done", "num"), "Forecast end"], rows, total=total)


def _notification_status(i, as_of: datetime) -> str:
    if i.classification != "Major" or not i.initial_due:
        return '<span class="muted">Not reportable</span>'
    parts = []
    for label, due, sent in (("Initial", i.initial_due, i.initial_sent), ("Intermediate", i.intermediate_due, i.intermediate_sent),
                             ("Final", i.final_due, i.final_sent)):
        if not due:
            continue
        if sent and sent <= as_of:
            parts.append(f"{label}: " + ('<span class="ok">on time</span>' if sent <= due else
                                         f'<span class="flag">{(sent - due).total_seconds() / 3600:.1f}h late</span>'))
        elif due <= as_of:
            parts.append(f'{label}: <span class="flag">overdue</span>')
        else:
            parts.append(f"{label}: due {esc(fdt(due))}")
    return "<br>".join(parts)


def resilience_section(c: _Ctx, group: str, since: date, as_of: date) -> str:
    end = datetime.combine(as_of, datetime.max.time())
    incs = [i for i in c.snap.incidents if i.governance_group == group and since < i.detected_at.date() <= as_of]
    majors = [i for i in incs if i.classification == "Major"]
    tests = [t for t in c.snap.tests if c.snap.function_group.get(t.function_id) == group and since < t.test_date <= as_of]
    fn = {f.id: f for f in c.snap.functions}
    crit = [p for p in c.snap.providers if p.governance_group == group and p.supports_critical]
    status = {}
    for p in crit:
        tested = T.exit_tested_as_of(p, as_of)
        status[p.code] = ("No exit plan" if not T.has_exit_plan_as_of(p, as_of) else "Never tested" if tested is None
                          else "Tested" if (as_of - tested).days <= 365 else "Test overdue")
    out = [tiles([("ICT incidents in period", str(len(incs))), ("Major (DORA)", str(len(majors))),
                  ("Scenario tests", str(len(tests))), ("Critical providers with tested exit plan", f"{sum(1 for s in status.values() if s == 'Tested')}/{len(crit)}")])]
    out.append(f'<p class="muted">Period {esc(fdate(since + timedelta(days=1)))} to {esc(fdate(as_of))}. Classification uses the DORA criteria '
               "(Delegated Regulation 2024/1772); reporting deadlines follow Delegated Regulation 2025/301.</p>")
    rows = [[f'<span class="mono">{esc(i.incident_ref)}</span>', esc(i.title), esc(fdt(i.detected_at)),
             (rag("Red").replace(">Red<", ">Major<") if i.classification == "Major" else esc("Not major")),
             esc(", ".join(CRITERIA_SHORT.get(x, x) for x in i.criteria_met)) or '<span class="muted">none</span>', _notification_status(i, end)]
            for i in sorted(incs, key=lambda i: (i.classification != "Major", i.detected_at))[:20]]
    out.append("<h3>ICT-related incidents</h3>" + table(["Incident", "Title", "Detected", "Classification", "Criteria met", "Regulatory reporting"],
                                                        rows, empty="No ICT-related incidents in the period."))
    rows = [[f'<span class="mono">{esc(t.test_ref)}</span>', esc(fn[t.function_id].name), esc(t.scenario), esc(t.test_type),
             f'<span class="num">{t.recovery_hours:g}h / {fn[t.function_id].impact_tolerance_hours:g}h</span>',
             flag(not t.within_tolerance, "Breach", "Within tolerance")] for t in tests]
    out.append("<h3>Scenario tests against impact tolerance</h3>" + table(["Test", "Function", "Scenario", "Type", ("Recovery / tolerance", "num"), "Result"],
                                                                          rows, empty="No scenario tests in the period."))
    rows = [[esc(p.name), esc(p.service), esc(", ".join(p.functions)),
             flag(status[p.code] != "Tested", status[p.code], status[p.code]),
             esc(fdate(T.exit_tested_as_of(p, as_of)))] for p in crit]
    out.append("<h3>Critical ICT third-party providers</h3>" + table(["Provider", "Service", "Functions supported", "Exit plan", "Last exit test"], rows))
    return "".join(out)


def issue_status_as_of(i, as_of: date) -> str:
    if i.closed_at and i.closed_at <= as_of:
        return "Closed"
    return "In Progress" if i.status == "Closed" else i.status


def audit_section(c: _Ctx, group: str, as_of: date) -> str:
    iss = [i for i in c.snap.issues if i.governance_group == group and i.raised_date <= as_of and not (i.closed_at and i.closed_at <= as_of)]
    due = {i.id: T._issue_due(i) for i in iss}
    past = [i for i in iss if due[i.id] < as_of]
    soon = [i for i in iss if as_of <= due[i.id] <= as_of + timedelta(days=30)]
    pending = [i for i in iss if issue_status_as_of(i, as_of) == "Pending Validation"]
    by_rating = {r: sum(1 for i in iss if i.rating == r) for r in ("Critical", "High", "Medium", "Low")}
    out = [tiles([("Open issues", str(len(iss))), ("Past due", str(len(past))), ("Due in next 30 days", str(len(soon))),
                  ("Pending validation", str(len(pending)))])]
    out.append("<p>Open by rating: " + ", ".join(f"{esc(r)} {n}" for r, n in by_rating.items()) + ".</p>")
    rows = [[f'<span class="mono">{esc(i.issue_ref)}</span>', esc(i.title), esc(i.source), esc(i.rating), esc(c.name(i.owner_id)),
             esc(fdate(due[i.id])) + (" <span class='muted'>(extended)</span>" if i.extension_approved else ""),
             flag(due[i.id] < as_of, "Past due") or flag(due[i.id] <= as_of + timedelta(days=30), "Due within 30 days")
             or esc(issue_status_as_of(i, as_of))]
            for i in sorted(iss, key=lambda i: due[i.id])]
    out.append(table(["Issue", "Title", "Source", "Rating", "Owner", "Due", "Status"], rows, empty="No open audit or regulatory issues."))
    return "".join(out)


def record_check_section(c: _Ctx, group: str | None, as_of: date) -> str:
    db = c.db
    run = db.execute(select(func.max(RecordCheckResult.as_of)).where(RecordCheckResult.as_of <= as_of)).scalar()
    if not run:
        return '<p class="muted">No record-check run before this date.</p>'
    res = list(db.execute(select(RecordCheckResult, RecordCheck).join(RecordCheck, RecordCheck.id == RecordCheckResult.check_id)
                          .where(RecordCheckResult.as_of == run).order_by(RecordCheck.code)).all())
    pop = sum(r.population for r, _ in res)
    exc = sum(r.exceptions for r, _ in res)
    ev = [(k, e) for r, k in res for e in (r.evidence or []) if group is None or e.get("group") == group]
    out = [f"<p>Latest run <b>{esc(fdate(run))}</b>: {len(res)} checks over {pop:,} records, {exc} exceptions "
           f"(pass rate <b>{100 * (pop - exc) / pop if pop else 100:.1f}%</b>)." +
           (f" {len(ev)} exceptions relate to {esc(T.GROUPS[group])}." if group else "") + "</p>"]
    rows = [[f'<span class="mono">{esc(k.code)}</span>', esc(k.name), esc(k.area), f'<span class="num">{r.population}</span>',
             f'<span class="num">{r.exceptions}</span>', f'<span class="num">{r.pass_rate:.1f}%</span>'] for r, k in res if r.exceptions]
    out.append(table(["Check", "Name", "Area", ("Records", "num"), ("Exceptions", "num"), ("Pass rate", "num")], rows, empty="All checks passed."))
    if ev:
        out.append("<h3>Exceptions followed up</h3>" + table(["Check", "Record", "Finding"],
                                                              [[f'<span class="mono">{esc(k.code)}</span>', esc(e.get("ref")), esc(e.get("reason"))]
                                                               for k, e in ev[:12]]))
    return "".join(out)


def strategy_section(c: _Ctx, group: str) -> str:
    out = []
    for s in c.snap.strategies:
        if s.governance_group != group:
            continue
        rows = []
        for o in s.objectives:
            rows.append([f'<span class="mono">{esc(o.code)}</span>', esc(o.pillar), esc(o.title), esc(o.metric),
                         f'<span class="num">{esc(fnum(o.baseline, o.unit))} → {esc(fnum(o.current, o.unit))} → {esc(fnum(o.target, o.unit))}</span>',
                         esc(fdate(o.target_date)), rag(T.objective_rag(o)) + f" {esc(o.status)}"])
        review_due = s.last_reviewed + timedelta(days=round(30.44 * s.review_months))
        out.append(f"<p><b>{esc(s.name)}</b> (v{esc(s.version)}, owner {esc(c.name(s.owner_id))}). Last reviewed {esc(fdate(s.last_reviewed))}; "
                   f"next review due {esc(fdate(review_due))}.</p>")
        out.append(table(["Code", "Pillar", "Objective", "Metric", ("Baseline → current → target", "num"), "Target date", "Status"], rows))
    return "".join(out) or '<p class="muted">No strategy for this group.</p>'


def decisions_section(c: _Ctx, m: ForumMeeting) -> str:
    items = [i for i in m.agenda if i.item_type == "For Decision"]
    if not items:
        return '<p class="muted">No items for decision.</p>'
    return "".join(f'<div class="decision"><b>{esc(i.seq)}. {esc(i.title)}</b><div class="muted">Paper {esc(i.paper_ref or "—")} · '
                   f"presented by {esc(c.name(i.presenter_id))}</div><p>The {esc('forum' if c.forums[m.forum_id].forum_type == 'Technology Forum' else 'committee')} "
                   f"is asked to consider and, if appropriate, approve the recommendation in the paper.</p></div>" for i in items)


def agenda_table(c: _Ctx, m: ForumMeeting) -> str:
    clock = datetime.combine(m.meeting_date, datetime.min.time()).replace(hour=10)
    rows = []
    for i in m.agenda:
        rows.append([f'<span class="nowrap">{clock:%H:%M}</span>', f"{i.seq}.", esc(i.title), esc(i.item_type), esc(c.name(i.presenter_id) if i.presenter_id else "—"),
                     f'<span class="mono">{esc(i.paper_ref or "—")}</span>', f'<span class="num">{i.duration_minutes} min</span>'])
        clock += timedelta(minutes=i.duration_minutes)
    return table(["Time", "#", "Item", "Type", "Presenter", "Paper", ("Duration", "num")], rows)


def _meeting(c: _Ctx, meeting_id: int) -> tuple[ForumMeeting, GovernanceForum, ForumMeeting | None, ForumMeeting | None]:
    m = next((x for x in c.snap.meetings if x.id == meeting_id), None)
    if m is None:
        raise ValueError(f"Unknown meeting {meeting_id}")
    f = c.forums[m.forum_id]
    sib = c.snap.meetings_by_forum.get(f.id, [])
    i = sib.index(m)
    return m, f, (sib[i - 1] if i > 0 else None), (sib[i + 1] if i + 1 < len(sib) else None)


# ------------------------------------------------------------------ meeting pack
def meeting_pack_html(db: Session, meeting_id: int) -> str:
    c = _Ctx(db)
    m, f, prev, _nxt = _meeting(c, meeting_id)
    g = f.governance_group
    issued = m.pack_issued_at
    as_of = issued or T.reporting_date(db)
    banner = None if issued else f"DRAFT: pack not yet issued. Content shown as of the reporting date {fdate(as_of)}; due for issue {fdate(m.pack_due_date)}."
    since = prev.meeting_date if prev else as_of - timedelta(days=31)
    topics = {i.topic for i in m.agenda}
    tech = f.forum_type == "Technology Forum"

    cover = (f'<section class="cover"><div class="eyebrow">Meeting pack · {esc(T.GROUPS[g])}</div><h1>{esc(f.name)}</h1>'
             f'<p class="muted">{esc(m.meeting_date.strftime("%A %d %B %Y"))} · {esc(m.location)}</p><dl class="meta">'
             f"<dt>Meeting reference</dt><dd class='mono'>{esc(m.meeting_ref)}</dd><dt>Chair</dt><dd>{esc(c.name(f.chair_id))}</dd>"
             f"<dt>Secretary</dt><dd>{esc(c.name(f.secretary_id))}</dd><dt>Pack version</dt><dd>{esc(m.pack_version or 'Draft')}</dd>"
             f"<dt>Pack issued</dt><dd>{esc(fdate(issued)) if issued else 'Not yet issued'} (due {esc(fdate(m.pack_due_date))})</dd>"
             f"<dt>Quorum</dt><dd>{f.quorum} voting members</dd><dt>Classification</dt><dd>Internal (synthetic)</dd></dl></section>")
    body = [cover, "<h2>Agenda</h2>", agenda_table(c, m)]

    prev_txt = "This is the forum's first meeting of the year."
    if prev:
        circ = prev.minutes_circulated_at if prev.minutes_circulated_at and prev.minutes_circulated_at <= as_of else None
        appr = prev.minutes_approved_at if prev.minutes_approved_at and prev.minutes_approved_at <= as_of else None
        prev_txt = (f"Minutes of {esc(prev.meeting_ref)} ({esc(fdate(prev.meeting_date))}): "
                    + (f"approved on {esc(fdate(appr))}." if appr else
                       f"draft circulated on {esc(fdate(circ))} and tabled for approval." if circ else
                       '<span class="flag">draft not yet circulated</span>.'))
    body += ['<section class="section"><h2>Previous minutes and action log</h2>', f"<p>{prev_txt}</p>", actions_section(c, f, prev, as_of), "</section>"]

    if tech or "KPIs" in topics:
        body += ['<section class="section"><h2>Technology KPI scorecard</h2>', scorecard_html(c, g, as_of, compact=not tech), "</section>"]
    if tech:
        body += ['<section class="section"><h2>Strategic portfolio and Finance update</h2>', portfolio_section(c, g, as_of), "</section>"]
    if tech or "Resilience" in topics or "ThirdParty" in topics:
        body += ['<section class="section"><h2>Operational resilience and ICT incidents</h2>', resilience_section(c, g, since, as_of), "</section>"]
    if tech or "Audit" in topics or "AuditPlan" in topics:
        body += ['<section class="section"><h2>Audit and regulatory issues</h2>', audit_section(c, g, as_of), "</section>"]
    if "Strategy" in topics:
        body += ['<section class="section"><h2>Technology strategy progress</h2>', strategy_section(c, g), "</section>"]
    if "Escalations" in topics:
        esc_acts = [a for a in c.snap.actions if a.escalated_to_forum_id == f.id and a.escalated_at and a.escalated_at <= as_of
                    and T.is_open_as_of(a, as_of)]
        body += ['<section class="section"><h2>Escalated actions</h2>', action_table(c, esc_acts, as_of), "</section>"]
    body += ['<section class="section"><h2>Record checks</h2>', record_check_section(c, g, as_of), "</section>"]
    body += ["<h2>Items for decision</h2>", decisions_section(c, m)]
    return document(f"Meeting pack {m.meeting_ref}", "".join(body), banner)


# ------------------------------------------------------------------ minutes
def minutes_html(db: Session, meeting_id: int) -> str:
    c = _Ctx(db)
    m, f, prev, nxt = _meeting(c, meeting_id)
    roles = {mem.stakeholder_id: (mem.role, mem.voting) for mem in f.members}
    groups: dict[str, list[str]] = {"Present": [], "Delegate": [], "Apologies": [], "Absent": []}
    for a in m.attendance:
        role = roles.get(a.stakeholder_id, ("Attendee", False))[0]
        groups.setdefault(a.status, []).append(f"{esc(c.name(a.stakeholder_id))} <span class='muted'>({esc(role)}; {esc(c.title(a.stakeholder_id))})</span>")
    voting_present = sum(1 for a in m.attendance if a.status in ("Present", "Delegate") and roles.get(a.stakeholder_id, ("", False))[1])
    if m.minutes_approved_at:
        approval = f"Approved on {fdate(m.minutes_approved_at)}" + (f" at {nxt.meeting_ref}" if nxt and nxt.meeting_date == m.minutes_approved_at else "") + "."
        banner = None
    elif m.minutes_circulated_at:
        approval = f"Draft circulated on {fdate(m.minutes_circulated_at)}; awaiting approval at the next meeting."
        banner = "DRAFT MINUTES: subject to approval"
    else:
        approval = f"Draft in preparation (due for circulation {fdate(m.minutes_due_date)})."
        banner = "DRAFT MINUTES: not yet circulated"
    body = [f'<section class="cover"><div class="eyebrow">Minutes · {esc(T.GROUPS[f.governance_group])}</div><h1>{esc(f.name)}</h1>'
            f'<p class="muted">{esc(m.meeting_date.strftime("%A %d %B %Y"))} · {esc(m.location)}</p><dl class="meta">'
            f"<dt>Meeting reference</dt><dd class='mono'>{esc(m.meeting_ref)}</dd><dt>Chair</dt><dd>{esc(c.name(f.chair_id))}</dd>"
            f"<dt>Secretary</dt><dd>{esc(c.name(f.secretary_id))}</dd><dt>Status</dt><dd>{esc(approval)}</dd></dl></section>"]
    body.append("<h2>Attendance</h2>")
    for status in ("Present", "Delegate", "Apologies", "Absent"):
        if groups.get(status):
            body.append(f"<h3>{esc(status)}</h3><ul>" + "".join(f"<li>{x}</li>" for x in groups[status]) + "</ul>")
    body.append(f"<p><b>Quorum:</b> {voting_present} of {f.quorum} required voting members present: "
                + ("the meeting was quorate.</p>" if m.quorum_met else '<span class="flag">the meeting was not quorate.</span></p>'))
    body.append("<h2>Minutes</h2>")
    items = {i.id: i for i in m.agenda}
    general = [e for e in m.minutes if e.agenda_item_id is None]
    for e in general:
        body.append(f"<p class='muted'>{esc(e.text)}</p>")
    for i in m.agenda:
        entries = [e for e in m.minutes if e.agenda_item_id == i.id]
        if not entries:
            continue
        body.append(f"<h3>{i.seq}. {esc(i.title)}</h3>")
        for e in entries:
            label = f"<b>Decision {esc(e.decision_ref)}:</b> " if e.kind == "Decision" else ""
            body.append(f"<p>{label}{esc(e.text)}</p>")
    decisions = [e for e in m.minutes if e.kind == "Decision"]
    body.append("<h2>Decisions</h2>" + table(["Reference", "Agenda item", "Decision"],
                                            [[f'<span class="mono">{esc(e.decision_ref)}</span>', esc(items[e.agenda_item_id].title if e.agenda_item_id in items else ""),
                                              esc(e.text)] for e in decisions], empty="No decisions were recorded."))
    acts = [a for a in c.snap.actions if a.meeting_id == m.id]
    body.append("<h2>Actions</h2>" + table(["Action", "Title", "Owner", "Priority", "Due", "Current status"],
                                          [[f'<span class="mono">{esc(a.action_ref)}</span>', esc(a.title), esc(c.name(a.owner_id)), esc(a.priority),
                                            esc(fdate(a.original_due_date or a.due_date)), esc(a.status)] for a in acts],
                                          empty="No actions were raised."))
    if prev:
        body.append(f'<p class="muted">Previous meeting: {esc(prev.meeting_ref)}. Next meeting: {esc(nxt.meeting_ref) if nxt else "to be scheduled"}.</p>')
    return document(f"Minutes {m.meeting_ref}", "".join(body), banner)


# ------------------------------------------------------------------ board paper
def board_paper_html(db: Session, group: str) -> str:
    if group not in T.GROUPS:
        raise ValueError(f"Unknown governance group {group}")
    c = _Ctx(db)
    snap = c.snap
    today = T.reporting_date(db)
    q = f"Q{(today.month - 1) // 3 + 1} {today.year}"
    board = snap.forum_by_code.get(BOARD_FORUM[group])
    tech_forum = snap.forum_by_code.get(T.TECH_FORUM[group])
    period, rows = scorecard_rows(c, group, today)
    counts = {x: sum(1 for r in rows if r["rag"] == x) for x in ("Green", "Amber", "Red")}
    reds = [r for r in rows if r["rag"] == "Red"]

    reps = [(p, T.latest_report(p, today)) for p in snap.projects if p.governance_group == group]
    reps = [(p, r) for p, r in reps if r and r.percent_complete < 100]
    budget = sum(p.budget_k for p, _ in reps)
    forecast = sum(r.forecast_k for _, r in reps)
    red_projects = [(p, r) for p, r in reps if r.rag_overall == "Red"]
    ytd = date(today.year, 1, 1)
    incs = [i for i in snap.incidents if i.governance_group == group and ytd <= i.detected_at.date() <= today]
    majors = [i for i in incs if i.classification == "Major"]
    late = [i for i in majors if i.initial_sent and i.initial_due and i.initial_sent > i.initial_due]
    tests = [t for t in snap.tests if snap.function_group.get(t.function_id) == group and ytd <= t.test_date <= today]
    breaches = [t for t in tests if not t.within_tolerance]
    acts = [a for a in snap.actions if a.governance_group == group and a.source != "Record Check" and T.is_open_as_of(a, today)]
    overdue = [a for a in acts if T.days_overdue_as_of(a, today) > 0]
    escalated = [a for a in acts if T.escalated_as_of(a, today)]
    issues = [i for i in snap.issues if i.governance_group == group and not (i.closed_at and i.closed_at <= today)]
    past_due = [i for i in issues if T._issue_due(i) < today]
    hi_issues = [i for i in issues if i.rating in ("Critical", "High")]
    crit = [p for p in snap.providers if p.governance_group == group and p.supports_critical]
    untested = [p for p in crit if not (T.has_exit_plan_as_of(p, today) and T.exit_tested_as_of(p, today)
                                        and (today - T.exit_tested_as_of(p, today)).days <= 365)]
    run = db.execute(select(func.max(RecordCheckResult.as_of)).where(RecordCheckResult.as_of <= today)).scalar()
    res = list(db.execute(select(RecordCheckResult, RecordCheck).join(RecordCheck, RecordCheck.id == RecordCheckResult.check_id)
                          .where(RecordCheckResult.as_of == run)).all()) if run else []
    pop = sum(r.population for r, _ in res)
    exc = sum(r.exceptions for r, _ in res)
    grp_ev = [(k, e) for r, k in res for e in (r.evidence or []) if e.get("group") == group]
    pass_rate = 100 * (pop - exc) / pop if pop else 100.0
    variance = 100 * (forecast - budget) / budget if budget else 0.0

    red_kpis = "; ".join(f"{r['kpi'].name} {fnum(r['value'], r['kpi'].unit)}" for r in reds)
    red_names = ", ".join(f"{p.code} {p.name}" for p, _ in red_projects)
    summary = [
        f"KPI scorecard for {esc(period or 'n/a')}: {counts['Green']} Green, {counts['Amber']} Amber and {counts['Red']} Red"
        + (f" ({esc(red_kpis)})." if reds else "."),
        f"Strategic portfolio: {len(reps)} active projects forecast {esc(money(forecast))} against budgets of {esc(money(budget))} ({variance:+.1f}%)"
        + (f"; Red: {esc(red_names)}." if red_projects else "; no project is Red."),
        f"Operational resilience: {len(incs)} ICT-related incidents this year, {len(majors)} major under DORA"
        + (f", of which {len(late)} initial notification{'s were' if len(late) != 1 else ' was'} late ({esc(', '.join(i.incident_ref for i in late))})" if late else ", all notified on time")
        + f"; {len(breaches)} of {len(tests)} scenario tests exceeded impact tolerance.",
        f"Actions: {len(acts)} open, {len(overdue)} overdue and {len(escalated)} escalated to a higher forum.",
        f"Audit and regulatory issues: {len(issues)} open ({len(hi_issues)} Critical or High), {len(past_due)} past due.",
        f"Governance records: the latest record-check run ({esc(fdate(run))}) tested {pop:,} records with a {pass_rate:.1f}% pass rate; "
        f"{len(grp_ev)} exceptions relate to {esc(T.GROUPS[group])} and are being followed up.",
    ]
    metrics = [["KPIs Green / Amber / Red", f"{counts['Green']} / {counts['Amber']} / {counts['Red']}"],
               ["Portfolio forecast vs budget", f"{variance:+.1f}%"],
               ["Red projects", str(len(red_projects))],
               ["Major ICT incidents (year to date)", str(len(majors))],
               ["Late DORA initial notifications", str(len(late))],
               ["Impact tolerance breaches (year to date)", f"{len(breaches)} of {len(tests)} tests"],
               ["Open / overdue / escalated actions", f"{len(acts)} / {len(overdue)} / {len(escalated)}"],
               ["Open / past-due audit issues", f"{len(issues)} / {len(past_due)}"],
               ["Critical providers with tested exit plan", f"{len(crit) - len(untested)} of {len(crit)}"],
               ["Record-check pass rate", f"{pass_rate:.1f}%"]]
    risks = []
    for r in reds:
        risks.append(["KPI", esc(f"{r['kpi'].code} {r['kpi'].name}"), esc(f"{fnum(r['value'], r['kpi'].unit)} ({threshold_text(r['kpi'])})"), esc(r["kpi"].owner.name if r["kpi"].owner else "")])
    for p, r in red_projects:
        risks.append(["Project", esc(f"{p.code} {p.name}"), esc(f"Forecast {money(r.forecast_k)} vs budget {money(p.budget_k)}; end {fdate(r.forecast_end)}"),
                      esc(c.name(p.tech_lead_id))])
    for i in past_due:
        risks.append(["Audit issue", esc(f"{i.issue_ref} {i.title}"), esc(f"{i.rating}; past due since {fdate(T._issue_due(i))}"), esc(c.name(i.owner_id))])
    for t in breaches:
        fn = next(f for f in snap.functions if f.id == t.function_id)
        risks.append(["Resilience", esc(f"{t.test_ref} {fn.name}"), esc(f"Recovered in {t.recovery_hours:g}h vs {fn.impact_tolerance_hours:g}h tolerance"), esc(c.name(fn.owner_id))])
    for p in untested:
        risks.append(["Third party", esc(p.name), esc("No tested exit plan in the last 12 months"), ""])
    for a in escalated:
        risks.append(["Escalated action", esc(f"{a.action_ref} {a.title}"), esc(f"Overdue {T.days_overdue_as_of(a, today)} days"), esc(c.name(a.owner_id))])

    asks = [f"Note the {esc(q)} technology update for {esc(T.GROUPS[group])}."]
    if escalated:
        asks.append(f"Note the {len(escalated)} escalated action{'s' if len(escalated) != 1 else ''} and the owners' revised plans.")
    if past_due:
        asks.append(f"Note the {len(past_due)} past-due audit issue{'s' if len(past_due) != 1 else ''} and the remediation plans.")
    strat = next((s for s in snap.strategies if s.governance_group == group), None)
    if strat and strat.last_reviewed + timedelta(days=round(30.44 * strat.review_months)) < today:
        asks.append(f"Agree the timetable for the overdue annual review of the {esc(strat.name)}.")
    if late:
        asks.append("Note the lessons learned from the late DORA initial notification and the updated incident runbook.")

    body = [f'<section class="cover"><div class="eyebrow">Board paper · {esc(q)}</div><h1>Quarterly technology update: {esc(T.GROUPS[group])}</h1>'
            f'<dl class="meta"><dt>To</dt><dd>{esc(board.name if board else "Board")}</dd>'
            f"<dt>From</dt><dd>{esc(c.name(tech_forum.chair_id) if tech_forum else '')}, chair of the {esc(tech_forum.name if tech_forum else 'Technology Forum')}</dd>"
            f"<dt>Prepared by</dt><dd>{esc(c.name(tech_forum.secretary_id) if tech_forum else '')}, Technology Governance</dd>"
            f"<dt>Reporting date</dt><dd>{esc(fdate(today))}</dd><dt>Purpose</dt><dd>For noting, with the decisions listed in section 4</dd>"
            f"<dt>Classification</dt><dd>Internal (synthetic)</dd></dl></section>",
            "<h2>1. Executive summary</h2><ul>" + "".join(f"<li>{s}</li>" for s in summary) + "</ul>",
            "<h2>2. Key metrics</h2>", table(["Measure", ("Position", "num")], [[esc(a), f'<span class="num">{esc(b)}</span>'] for a, b in metrics]),
            bars([(f"KPIs {x}", float(counts[x]), RAG_COLOR[x]) for x in ("Green", "Amber", "Red")]),
            "<h2>3. Top risks and issues</h2>", table(["Type", "Item", "Position", "Owner"], risks, empty="No significant risks or issues to report."),
            "<h2>4. Decisions and noting sought</h2><ol>" + "".join(f"<li>{a}</li>" for a in asks) + "</ol>",
            '<section class="section"><h2>Appendix: KPI scorecard</h2>', scorecard_html(c, group, today), "</section>"]
    return document(f"Quarterly technology update {T.GROUPS[group]} {q}", "".join(body))


# ------------------------------------------------------------------ workbook
def _style(ws) -> None:
    head_fill = PatternFill("solid", fgColor="14213D")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    if ws.max_row > 1 and ws.max_column:
        ws.auto_filter.ref = ws.dimensions
    for col in ws.columns:
        width = max(len(str(c.value)) if c.value is not None else 0 for c in col[:300])
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(60, max(9, width + 2))


def governance_workbook_xlsx(db: Session) -> bytes:
    from ..routers import techgov as api  # serialisers shared with the API

    summary = api.summary(db, None)
    kp = api.kpis(db, None)
    acts = api.actions(db, None)
    meets = api.meetings(db, None)
    projs = api.projects(db, None)
    resil = api.resilience(db, None)
    issues = api.audit_issues(db, None)
    checks = api.record_checks(db, None)

    s = summary
    summary_rows = [("Reporting date", s["reporting_date"]), ("Latest KPI period", s["kpi_period"]),
                    ("Open actions", s["actions"]["open"]), ("Overdue actions", s["actions"]["overdue"]),
                    ("Escalated open actions", s["actions"]["escalated_open"]), ("Major ICT incidents (year to date)", s["resilience"]["major_incidents_ytd"]),
                    ("Late DORA initial notifications", s["resilience"]["late_notifications"]),
                    ("Impact tolerance breaches (year to date)", s["resilience"]["tolerance_breaches_ytd"]),
                    ("Open audit issues", s["audit"]["open"]), ("Past-due audit issues", s["audit"]["past_due"]),
                    ("Record-check pass rate (latest run)", s["record_checks"]["pass_rate"]),
                    ("Record-check exceptions (latest run)", s["record_checks"]["exceptions"]),
                    *[(f"{g} portfolio forecast vs budget (%)", s["portfolio"][g]["variance_pct"]) for g in T.GROUPS],
                    ("Data", "SYNTHETIC portfolio data, not real institution data")]
    score = [{"group": g, "code": r["code"], "kpi": r["name"], "unit": r["unit"], "period": s["kpi_period"], "value": r["value"], "rag": r["rag"],
              "prior_month": r["prev_value"], "direction": r["direction"], "green": r["green"], "amber": r["amber"], "derived": r["derived"]}
             for g in T.GROUPS for r in s["scorecard"][g]]
    hist = [{"group": g, "code": d["code"], "kpi": d["name"], "period": v["period"], "value": v["value"], "rag": v["rag"],
             "submitted_at": v["submitted_at"], "submitted_by": v["submitted_by"], "late": v["late"], "comment": v["comment"]}
            for d in kp["definitions"] for g in T.GROUPS for v in d["series"][g]]
    action_rows = [{k: v for k, v in a.items() if k not in ("history", "owner_id", "meeting_id")} | {"changes": len(a["history"])} for a in acts]
    decisions = []
    for m in db.execute(select(ForumMeeting).order_by(ForumMeeting.meeting_date)).scalars():
        f = db.get(GovernanceForum, m.forum_id)
        titles = {i.id: i.title for i in m.agenda}
        for e in m.minutes:
            if e.kind == "Decision":
                decisions.append({"meeting_ref": m.meeting_ref, "forum": f.code, "meeting_date": m.meeting_date.isoformat(),
                                  "decision_ref": e.decision_ref, "agenda_item": titles.get(e.agenda_item_id, ""), "decision": e.text})
    proj_rows, recon = [], []
    for p in projs:
        lt = p["latest"] or {}
        proj_rows.append({"code": p["code"], "name": p["name"], "group": p["governance_group"], "entity": p["legal_entity"], "objective": p["objective_code"],
                          "phase": p["phase"], "sponsor": p["business_sponsor"], "tech_lead": p["tech_lead"], "product_owner": p["product_owner"],
                          "finance_partner": p["finance_partner"], "regulatory_driver": p["regulatory_driver"], "budget_k": p["budget_k"],
                          "forecast_k": lt.get("forecast_k"), "actuals_reported_k": lt.get("actuals_to_date_k"), "ledger_k": p["ledger_to_date_k"],
                          "rag_overall": lt.get("rag_overall"), "rag_schedule": lt.get("rag_schedule"), "rag_budget": lt.get("rag_budget"),
                          "percent_complete": lt.get("percent_complete"), "planned_end": p["planned_end"], "forecast_end": lt.get("forecast_end"),
                          "report_period": lt.get("period")})
        for h in p["history"]:
            var = 100 * (h["actuals_to_date_k"] - h["ledger_k"]) / h["ledger_k"] if h["ledger_k"] else None
            recon.append({"project": p["code"], "period": h["period"], "reported_actuals_k": h["actuals_to_date_k"], "ledger_k": h["ledger_k"],
                          "variance_pct": round(var, 1) if var is not None else None, "exception_over_5pct": bool(var is not None and abs(var) > 5)})
    incidents = [{k: v for k, v in i.items() if k != "id"} | {"criteria_met": ", ".join(i["criteria_met"])} for i in resil["incidents"]]
    tests = [t | {"actions": ", ".join(t["actions"])} for t in resil["tests"]]
    providers = [p | {"functions": ", ".join(p["functions"]), "data_locations": ", ".join(p["data_locations"]), "exit_tests": ", ".join(p["exit_tests"])}
                 for p in resil["providers"]]
    issue_rows = [{k: v for k, v in i.items() if k not in ("id", "actions", "description")} | {"actions": len(i["actions"])} for i in issues]
    check_rows = [{"as_of": h["as_of"], "code": c["code"], "check": c["name"], "area": c["area"], "severity": c["severity"],
                   "population": h["population"], "exceptions": h["exceptions"], "pass_rate": h["pass_rate"]}
                  for c in checks["checks"] for h in c["history"]]

    sheets = [("Summary", pd.DataFrame(summary_rows, columns=["Measure", "Value"])), ("KPI Scorecard", pd.DataFrame(score)),
              ("KPI History", pd.DataFrame(hist)), ("Action Log", pd.DataFrame(action_rows)), ("Meetings", pd.DataFrame(meets)),
              ("Decisions", pd.DataFrame(decisions)), ("Projects", pd.DataFrame(proj_rows)), ("Finance Reconciliation", pd.DataFrame(recon)),
              ("ICT Incidents", pd.DataFrame(incidents)), ("Resilience Tests", pd.DataFrame(tests)), ("ICT Third Parties", pd.DataFrame(providers)),
              ("Audit Issues", pd.DataFrame(issue_rows)), ("Record Checks", pd.DataFrame(check_rows))]
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets:
            (df if not df.empty else pd.DataFrame([{"note": "No rows"}])).to_excel(xw, sheet_name=name, index=False)
        for ws in xw.book.worksheets:
            _style(ws)
        xw.book["Summary"].column_dimensions["A"].width = 44
    return buf.getvalue()
