"""Technology governance services: dates, RAG, the action log, KPI derivation and record checks.

Everything that looks back in time is computed "as of" a date from the records' own dates
(raised, closed, extended, escalated, submitted), so the same functions serve the live views,
historical meeting packs and the monthly record-check runs replayed by the seed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Callable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..models import (
    AuditIssue,
    CriticalFunction,
    ForumMeeting,
    GovernanceAction,
    GovernanceForum,
    IctIncident,
    IctThirdParty,
    KpiDefinition,
    KpiValue,
    LegalEntity,
    RecordCheck,
    RecordCheckResult,
    ResilienceTest,
    Stakeholder,
    StrategicObjective,
    TechProject,
    TechStrategy,
)
from .audit import AuditTrail

GROUPS = {"SE": "EMEA Guard Bank SE", "IE": "Ireland"}
TECH_FORUM = {"SE": "SE-TF", "IE": "IE-TF"}
RAG_RANK = {"Green": 1, "Amber": 2, "Red": 3}
PRIORITY_RANK = {"Low": 1, "Medium": 2, "High": 3, "Critical": 4}
ESCALATION_DAYS = 30  # actions more than this many days overdue must be escalated to the parent forum
MAX_EXTENSIONS = 2
WINDOW_DAYS = 92  # rolling window for meeting timeliness checks
KPI_DEADLINE_BD = 4  # KPI submissions due by the 4th business day after month end


# ------------------------------------------------------------------ dates
def add_business_days(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    remaining = abs(n)
    while remaining:
        d += timedelta(days=step)
        if d.weekday() < 5:
            remaining -= 1
    return d


def business_days_between(a: date, b: date) -> int:
    """Business days from a to b (positive when b is later). Weekends excluded; public holidays not modelled."""
    if a == b:
        return 0
    sign = 1 if b > a else -1
    lo, hi = (a, b) if b > a else (b, a)
    n, d = 0, lo
    while d < hi:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return sign * n


def period_of(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def period_end(period: str) -> date:
    y, m = (int(x) for x in period.split("-"))
    nxt = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    return nxt - timedelta(days=1)


def prev_period(period: str, n: int = 1) -> str:
    y, m = (int(x) for x in period.split("-"))
    m -= n
    while m <= 0:
        m += 12
        y -= 1
    return f"{y}-{m:02d}"


def periods_between(first: str, last: str) -> list[str]:
    out, p = [], first
    while p <= last:
        out.append(p)
        y, m = (int(x) for x in p.split("-"))
        p = f"{y + (m == 12)}-{1 if m == 12 else m + 1:02d}"
    return out


def last_complete_period(as_of: date) -> str:
    return prev_period(period_of(as_of))


def reporting_date(db: Session) -> date:
    """The governance reporting date: the latest record-check run, or today when none has run."""
    return db.execute(select(func.max(RecordCheckResult.as_of))).scalar() or date.today()


# ------------------------------------------------------------------ RAG
def rag_for(kpi: KpiDefinition, value: float) -> str:
    if kpi.direction == "higher":
        return "Green" if value >= kpi.green else "Amber" if value >= kpi.amber else "Red"
    return "Green" if value <= kpi.green else "Amber" if value <= kpi.amber else "Red"


def worst_rag(*rags: str) -> str:
    return max(rags, key=lambda r: RAG_RANK.get(r, 0))


# ------------------------------------------------------------------ actions, as of a date
def due_as_of(a: GovernanceAction, d: date) -> date | None:
    due = a.original_due_date or a.due_date
    for h in sorted(a.history or [], key=lambda x: x["date"]):
        if h.get("change") == "due_date" and h["date"] <= d.isoformat() and h.get("to"):
            due = date.fromisoformat(h["to"])
    return due


def is_open_as_of(a: GovernanceAction, d: date) -> bool:
    return a.raised_at <= d and (a.closed_at is None or a.closed_at > d)


def days_overdue_as_of(a: GovernanceAction, d: date) -> int:
    due = due_as_of(a, d)
    if not is_open_as_of(a, d) or due is None or due >= d:
        return 0
    return (d - due).days


def extensions_as_of(a: GovernanceAction, d: date) -> int:
    return sum(1 for h in (a.history or []) if h.get("change") == "due_date" and h["date"] <= d.isoformat())


def rebaselined_as_of(a: GovernanceAction, d: date) -> bool:
    return any(h.get("change") == "rebaseline" and h["date"] <= d.isoformat() for h in (a.history or []))


def escalated_as_of(a: GovernanceAction, d: date) -> bool:
    return a.escalated_at is not None and a.escalated_at <= d


def action_state(a: GovernanceAction, today: date) -> dict:
    """Live view of an action: its CURRENT status and due date against the reporting date.

    Historical views (meeting packs, KPI derivation, record checks) use the as-of functions above instead,
    so an action closed or extended after the reporting date is shown correctly in both.
    """
    if a.status == "Closed" or a.due_date is None or a.due_date >= today:
        return {"overdue": False, "days_overdue": 0, "escalation_due": False}
    days = (today - a.due_date).days
    return {"overdue": True, "days_overdue": days,
            "escalation_due": days > ESCALATION_DAYS and a.escalated_at is None and a.source != "Record Check"}


# ------------------------------------------------------------------ snapshot
@dataclass
class GovSnapshot:
    forums: list[GovernanceForum]
    meetings: list[ForumMeeting]
    actions: list[GovernanceAction]
    kpis: list[KpiDefinition]
    kpi_values: list[KpiValue]
    projects: list[TechProject]
    incidents: list[IctIncident]
    tests: list[ResilienceTest]
    functions: list[CriticalFunction]
    providers: list[IctThirdParty]
    issues: list[AuditIssue]
    strategies: list[TechStrategy]
    entities: list[LegalEntity]
    people: dict[int, Stakeholder] = field(default_factory=dict)

    def __post_init__(self):
        self.forum_by_id = {f.id: f for f in self.forums}
        self.forum_by_code = {f.code: f for f in self.forums}
        self.meetings_by_forum: dict[int, list[ForumMeeting]] = {}
        for m in sorted(self.meetings, key=lambda m: (m.meeting_date, m.id)):
            self.meetings_by_forum.setdefault(m.forum_id, []).append(m)
        self.kpi_by_id = {k.id: k for k in self.kpis}
        self.values = {(v.kpi_id, v.governance_group, v.period): v for v in self.kpi_values}
        self.actions_by_test: dict[int, list[GovernanceAction]] = {}
        for a in self.actions:
            if a.resilience_test_id:
                self.actions_by_test.setdefault(a.resilience_test_id, []).append(a)
        self.function_group = {f.id: f.governance_group for f in self.functions}

    def secretary(self, group: str) -> int | None:
        f = self.forum_by_code.get(TECH_FORUM.get(group, ""))
        return f.secretary_id if f else None

    def person_by_title(self, prefix: str) -> int | None:
        return next((p.id for p in self.people.values() if p.title.startswith(prefix)), None)


def load_snapshot(db: Session) -> GovSnapshot:
    return GovSnapshot(
        forums=list(db.execute(select(GovernanceForum).options(selectinload(GovernanceForum.members)).order_by(GovernanceForum.id)).scalars()),
        meetings=list(db.execute(select(ForumMeeting).options(selectinload(ForumMeeting.attendance), selectinload(ForumMeeting.minutes),
                                                              selectinload(ForumMeeting.agenda)).order_by(ForumMeeting.id)).scalars()),
        actions=list(db.execute(select(GovernanceAction).order_by(GovernanceAction.id)).scalars()),
        kpis=list(db.execute(select(KpiDefinition).order_by(KpiDefinition.id)).scalars()),
        kpi_values=list(db.execute(select(KpiValue).order_by(KpiValue.id)).scalars()),
        projects=list(db.execute(select(TechProject).options(selectinload(TechProject.reports), selectinload(TechProject.finance))
                                 .order_by(TechProject.id)).scalars()),
        incidents=list(db.execute(select(IctIncident).order_by(IctIncident.id)).scalars()),
        tests=list(db.execute(select(ResilienceTest).order_by(ResilienceTest.id)).scalars()),
        functions=list(db.execute(select(CriticalFunction).order_by(CriticalFunction.id)).scalars()),
        providers=list(db.execute(select(IctThirdParty).order_by(IctThirdParty.id)).scalars()),
        issues=list(db.execute(select(AuditIssue).order_by(AuditIssue.id)).scalars()),
        strategies=list(db.execute(select(TechStrategy).options(selectinload(TechStrategy.objectives)).order_by(TechStrategy.id)).scalars()),
        entities=list(db.execute(select(LegalEntity).order_by(LegalEntity.id)).scalars()),
        people={p.id: p for p in db.execute(select(Stakeholder).order_by(Stakeholder.id)).scalars()},
    )


# ------------------------------------------------------------------ portfolio helpers
def latest_report(p: TechProject, as_of: date):
    reps = [r for r in p.reports if r.report_date <= as_of]
    return reps[-1] if reps else None


def ledger_to(p: TechProject, period: str) -> float:
    return round(sum(f.amount_k for f in p.finance if f.period <= period), 1)


def report_for(p: TechProject, period: str):
    return next((r for r in p.reports if r.period == period), None)


def has_exit_plan_as_of(p: IctThirdParty, d: date) -> bool:
    return bool(p.exit_plan) and (p.exit_plan_since is None or p.exit_plan_since <= d)


def exit_tested_as_of(p: IctThirdParty, d: date) -> date | None:
    tests = [date.fromisoformat(x) for x in (p.exit_tests or []) if x <= d.isoformat()]
    return max(tests) if tests else None


# ------------------------------------------------------------------ KPI derivation
def _pct(n: float, d: float) -> float:
    return round(100.0 * n / d, 1)


def derive_kpi(snap: GovSnapshot, derivation: str, group: str, period: str) -> float | None:
    """Recompute a derived KPI for a group and month from the platform's own records."""
    end = period_end(period)
    start = date(end.year, end.month, 1)
    year_start = date(end.year, 1, 1)
    if derivation == "incidents_major":
        return float(sum(1 for i in snap.incidents if i.governance_group == group and i.classification == "Major"
                         and start <= i.detected_at.date() <= end))
    if derivation == "incidents_on_time":
        due = [i for i in snap.incidents if i.governance_group == group and i.classification == "Major" and i.initial_due
               and year_start <= i.initial_due.date() <= end]
        if not due:
            return None
        return _pct(sum(1 for i in due if i.initial_sent and i.initial_sent <= i.initial_due), len(due))
    if derivation in ("overdue_audit_actions", "overdue_forum_actions"):
        src = "Audit" if derivation == "overdue_audit_actions" else "Forum"
        return float(sum(1 for a in snap.actions if a.source == src and a.governance_group == group
                         and days_overdue_as_of(a, end) > 0))
    if derivation == "projects_green":
        reps = [r for p in snap.projects if p.governance_group == group for r in [report_for(p, period)] if r]
        return _pct(sum(1 for r in reps if r.rag_overall == "Green"), len(reps)) if reps else None
    if derivation == "budget_variance":
        pairs = [(p.budget_k, r.forecast_k) for p in snap.projects if p.governance_group == group for r in [report_for(p, period)] if r]
        if not pairs:
            return None
        budget = sum(b for b, _ in pairs)
        return round(100.0 * (sum(f for _, f in pairs) - budget) / budget, 1)
    if derivation == "tests_within_tolerance":
        tests = [t for t in snap.tests if snap.function_group.get(t.function_id) == group and year_start <= t.test_date <= end]
        return _pct(sum(1 for t in tests if t.within_tolerance), len(tests)) if tests else None
    if derivation == "providers_exit_tested":
        crit = [p for p in snap.providers if p.governance_group == group and p.supports_critical]
        if not crit:
            return None
        ok = 0
        for p in crit:
            tested = exit_tested_as_of(p, end)
            ok += bool(has_exit_plan_as_of(p, end) and tested and (end - tested).days <= 365)
        return _pct(ok, len(crit))
    raise ValueError(f"Unknown KPI derivation {derivation}")


def kpi_matches(kpi: KpiDefinition, reported: float, derived: float) -> bool:
    return abs(reported - derived) < (0.5 if kpi.unit == "%" else 0.01)


# ------------------------------------------------------------------ record checks
@dataclass
class CheckOutcome:
    """population: one record id per record tested. exceptions: {key, ref, entity, id, group, reason, owner_id}.

    An exception key is "<record id>" or "<record id>|<fact>": the fact (a due date, an extension count,
    a reporting period) makes a changed exception a new one, so it is followed up again.
    """
    population: list[str] = field(default_factory=list)
    exceptions: list[dict] = field(default_factory=list)


def _ex(key: str, ref: str, entity: str, id_, group: str, reason: str, owner_id: int | None = None) -> dict:
    return {"key": key, "ref": ref, "entity": entity, "id": id_, "group": group, "reason": reason, "owner_id": owner_id}


def _window_meetings(snap: GovSnapshot, as_of: date) -> list[ForumMeeting]:
    return [m for m in snap.meetings if as_of - timedelta(days=WINDOW_DAYS) <= m.meeting_date <= as_of]


def _group_of_meeting(snap: GovSnapshot, m: ForumMeeting) -> str:
    return snap.forum_by_id[m.forum_id].governance_group


def rc01_packs(snap, as_of):
    out = CheckOutcome()
    for m in snap.meetings:
        if not (as_of - timedelta(days=WINDOW_DAYS) <= m.pack_due_date <= as_of):
            continue
        g = _group_of_meeting(snap, m)
        key = f"RC-01:{m.meeting_ref}"
        out.population.append(key)
        issued = m.pack_issued_at if m.pack_issued_at and m.pack_issued_at <= as_of else None
        if issued is None:
            out.exceptions.append(_ex(key, m.meeting_ref, "meeting", m.id, g, f"Pack not issued; due {m.pack_due_date.isoformat()}", snap.secretary(g)))
        elif issued > m.pack_due_date:
            late = business_days_between(m.pack_due_date, issued)
            out.exceptions.append(_ex(key, m.meeting_ref, "meeting", m.id, g,
                                      f"Pack issued {late} business day(s) late ({business_days_between(issued, m.meeting_date)} before the meeting)",
                                      snap.secretary(g)))
    return out


def rc02_minutes_circulated(snap, as_of):
    out = CheckOutcome()
    for m in _window_meetings(snap, as_of):
        if m.minutes_due_date > as_of:
            continue
        g = _group_of_meeting(snap, m)
        key = f"RC-02:{m.meeting_ref}"
        out.population.append(key)
        circ = m.minutes_circulated_at if m.minutes_circulated_at and m.minutes_circulated_at <= as_of else None
        if circ is None:
            out.exceptions.append(_ex(key, m.meeting_ref, "meeting", m.id, g, f"Draft minutes not circulated; due {m.minutes_due_date.isoformat()}", snap.secretary(g)))
        elif circ > m.minutes_due_date:
            out.exceptions.append(_ex(key, m.meeting_ref, "meeting", m.id, g,
                                      f"Draft minutes circulated {business_days_between(m.minutes_due_date, circ)} business day(s) late",
                                      snap.secretary(g)))
    return out


def rc03_minutes_approved(snap, as_of):
    out = CheckOutcome()
    for f in snap.forums:
        ms = [m for m in snap.meetings_by_forum.get(f.id, []) if m.meeting_date <= as_of]
        for prev, nxt in zip(ms, ms[1:], strict=False):
            if not (as_of - timedelta(days=WINDOW_DAYS) <= nxt.meeting_date <= as_of):
                continue
            key = f"RC-03:{prev.meeting_ref}"
            out.population.append(key)
            appr = prev.minutes_approved_at if prev.minutes_approved_at and prev.minutes_approved_at <= as_of else None
            if appr is None or appr > nxt.meeting_date:
                out.exceptions.append(_ex(key, prev.meeting_ref, "meeting", prev.id, f.governance_group,
                                          f"Minutes not approved at the next meeting ({nxt.meeting_ref}, {nxt.meeting_date.isoformat()})",
                                          f.secretary_id))
    return out


def rc04_quorum(snap, as_of):
    out = CheckOutcome()
    for m in _window_meetings(snap, as_of):
        if not any(e.kind == "Decision" for e in m.minutes):
            continue
        g = _group_of_meeting(snap, m)
        key = f"RC-04:{m.meeting_ref}"
        out.population.append(key)
        if m.quorum_met is False:
            out.exceptions.append(_ex(key, m.meeting_ref, "meeting", m.id, g, "Decisions recorded at a meeting that was not quorate", snap.secretary(g)))
    return out


def rc05_attendance(snap, as_of):
    out = CheckOutcome()
    for f in snap.forums:
        held = [m for m in snap.meetings_by_forum.get(f.id, []) if m.meeting_date <= as_of and m.meeting_date.year == as_of.year and m.attendance]
        if len(held) < 3:
            continue
        for mem in f.members:
            if not mem.voting:
                continue
            seen = [a.status for m in held for a in m.attendance if a.stakeholder_id == mem.stakeholder_id]
            if not seen:
                continue
            rid = f"RC-05:{f.code}:{mem.stakeholder_id}"
            key = f"{rid}|{as_of.year}"
            out.population.append(rid)
            rate = 100.0 * sum(1 for s in seen if s in ("Present", "Delegate")) / len(seen)
            if rate < 75:
                who = snap.people.get(mem.stakeholder_id)
                out.exceptions.append(_ex(key, f"{f.code} / {who.name if who else mem.stakeholder_id}", "member", mem.id, f.governance_group,
                                          f"Attendance {rate:.0f}% year to date (below 75%)", f.secretary_id))
    return out


def rc06_terms_of_reference(snap, as_of):
    out = CheckOutcome()
    for f in snap.forums:
        due = f.tor_last_reviewed + timedelta(days=round(30.44 * f.tor_review_months))
        rid = f"RC-06:{f.code}"
        key = f"{rid}|{due.isoformat()}"
        out.population.append(rid)
        if due < as_of:
            out.exceptions.append(_ex(key, f.code, "forum", f.id, f.governance_group,
                                      f"Terms of reference review overdue since {due.isoformat()}", f.secretary_id))
    return out


def rc07_action_fields(snap, as_of):
    out = CheckOutcome()
    for a in snap.actions:
        if not is_open_as_of(a, as_of):
            continue
        key = f"RC-07:{a.action_ref}"
        out.population.append(key)
        missing = [x for x, v in (("owner", a.owner_id), ("due date", due_as_of(a, as_of))) if not v]
        if missing:
            out.exceptions.append(_ex(key, a.action_ref, "action", a.id, a.governance_group, f"Open action has no {' or '.join(missing)}",
                                      snap.secretary(a.governance_group)))
    return out


def rc08_escalation(snap, as_of):
    out = CheckOutcome()
    for a in snap.actions:
        if a.source == "Record Check":
            continue
        over = days_overdue_as_of(a, as_of)
        if over <= ESCALATION_DAYS:
            continue
        key = f"RC-08:{a.action_ref}"
        out.population.append(key)
        if not escalated_as_of(a, as_of):
            out.exceptions.append(_ex(key, a.action_ref, "action", a.id, a.governance_group,
                                      f"{over} days overdue and not escalated to the parent forum", snap.secretary(a.governance_group)))
    return out


def rc09_evidence(snap, as_of):
    out = CheckOutcome()
    for a in snap.actions:
        if a.closed_at is None or a.closed_at > as_of:
            continue
        key = f"RC-09:{a.action_ref}"
        out.population.append(key)
        if not (a.closure_evidence or "").strip():
            out.exceptions.append(_ex(key, a.action_ref, "action", a.id, a.governance_group, "Closed without closure evidence",
                                      a.owner_id or snap.secretary(a.governance_group)))
    return out


def rc10_extensions(snap, as_of):
    out = CheckOutcome()
    for a in snap.actions:
        if not is_open_as_of(a, as_of):
            continue
        n = extensions_as_of(a, as_of)
        rid = f"RC-10:{a.action_ref}"
        key = f"{rid}|{n}"
        out.population.append(rid)
        if n > MAX_EXTENSIONS and not rebaselined_as_of(a, as_of):
            out.exceptions.append(_ex(key, a.action_ref, "action", a.id, a.governance_group,
                                      f"Due date extended {n} times without a forum-approved re-baseline", snap.secretary(a.governance_group)))
    return out


def kpi_deadline(period: str) -> date:
    """KPI submissions are due by the 4th business day after month end."""
    return add_business_days(period_end(period), KPI_DEADLINE_BD)


def _kpi_periods(as_of: date) -> list[str]:
    last = last_complete_period(as_of)
    if (as_of - period_end(last)).days < 10:  # allow 10 days after month end for the 4-business-day deadline
        last = prev_period(last)
    return [prev_period(last, 2), prev_period(last, 1), last]


def rc11_kpi_complete(snap, as_of):
    out = CheckOutcome()
    for p in _kpi_periods(as_of):
        if p < "2026-01":
            continue
        for k in snap.kpis:
            if k.derived:
                continue
            for g in GROUPS:
                key = f"RC-11:{k.code}:{g}:{p}"
                out.population.append(key)
                v = snap.values.get((k.id, g, p))
                deadline = kpi_deadline(p)
                if v is None or v.submitted_at > as_of:
                    out.exceptions.append(_ex(key, f"{k.code} {g} {p}", "kpi", k.id, g,
                                              f"{k.name}: value for {p} not submitted (due {deadline.isoformat()})", snap.secretary(g)))
                elif v.submitted_at > deadline:
                    out.exceptions.append(_ex(key, f"{k.code} {g} {p}", "kpi", k.id, g,
                                              f"{k.name}: value for {p} submitted {business_days_between(deadline, v.submitted_at)} business day(s) late",
                                              snap.secretary(g)))
    return out


def rc12_kpi_accuracy(snap, as_of):
    out = CheckOutcome()
    for p in _kpi_periods(as_of):
        if p < "2026-01":
            continue
        for k in snap.kpis:
            if not k.derived:
                continue
            for g in GROUPS:
                v = snap.values.get((k.id, g, p))
                if v is None or v.submitted_at > as_of:
                    continue
                derived = derive_kpi(snap, k.derivation, g, p)
                if derived is None:
                    continue
                key = f"RC-12:{k.code}:{g}:{p}"
                out.population.append(key)
                if not kpi_matches(k, v.value, derived):
                    out.exceptions.append(_ex(key, f"{k.code} {g} {p}", "kpi_value", v.id, g,
                                              f"{k.name}: pack reports {v.value:g}, records show {derived:g}", snap.secretary(g)))
    return out


def rc13_finance(snap, as_of):
    out = CheckOutcome()
    for p in snap.projects:
        r = latest_report(p, as_of)
        if r is None:
            continue
        rid = f"RC-13:{p.code}"
        key = f"{rid}|{r.period}"
        out.population.append(rid)
        ledger = ledger_to(p, r.period)
        if ledger and abs(r.actuals_to_date_k - ledger) / ledger > 0.05:
            out.exceptions.append(_ex(key, f"{p.code} {r.period}", "status_report", r.id, p.governance_group,
                                      f"Reported actuals EUR {r.actuals_to_date_k:,.0f}k vs Finance ledger EUR {ledger:,.0f}k "
                                      f"({100 * (r.actuals_to_date_k - ledger) / ledger:+.1f}%)", p.finance_partner_id))
    return out


def rc14_status_current(snap, as_of):
    out = CheckOutcome()
    for p in snap.projects:
        r = latest_report(p, as_of)
        if p.start_date > as_of or (r is not None and r.percent_complete >= 100):
            continue
        rid = f"RC-14:{p.code}"
        key = f"{rid}|{r.period if r else 'none'}"
        out.population.append(rid)
        age = (as_of - r.report_date).days if r else None
        if r is None or age > 35:
            out.exceptions.append(_ex(key, p.code, "project", p.id, p.governance_group,
                                      "No status report" if r is None else f"Last status report {age} days old ({r.period})", p.tech_lead_id))
    return out


def rc15_rag_consistency(snap, as_of):
    out = CheckOutcome()
    for p in snap.projects:
        r = latest_report(p, as_of)
        if r is None:
            continue
        rid = f"RC-15:{p.code}"
        key = f"{rid}|{r.period}"
        out.population.append(rid)
        over = r.forecast_k / p.budget_k - 1
        slip = (r.forecast_end - p.planned_end).days
        if r.rag_overall == "Green" and (over > 0.10 or slip > 30):
            why = []
            if over > 0.10:
                why.append(f"forecast {100 * over:+.0f}% over budget")
            if slip > 30:
                why.append(f"forecast end {slip} days after plan")
            out.exceptions.append(_ex(key, f"{p.code} {r.period}", "status_report", r.id, p.governance_group,
                                      "Reported Green but " + " and ".join(why), p.tech_lead_id))
    return out


def _issue_due(i: AuditIssue) -> date:
    return i.revised_due if (i.revised_due and i.extension_approved) else i.original_due


def rc16_audit_due(snap, as_of):
    out = CheckOutcome()
    for i in snap.issues:
        if i.raised_date > as_of or (i.closed_at and i.closed_at <= as_of):
            continue
        due = _issue_due(i)
        rid = f"RC-16:{i.issue_ref}"
        key = f"{rid}|{due.isoformat()}"
        out.population.append(rid)
        if due < as_of:
            why = f"Past due since {due.isoformat()}"
            if i.revised_due and not i.extension_approved:
                why += " (revised date proposed but extension not approved)"
            out.exceptions.append(_ex(key, i.issue_ref, "audit_issue", i.id, i.governance_group, why, i.owner_id))
    return out


def rc17_audit_validated(snap, as_of):
    out = CheckOutcome()
    for i in snap.issues:
        if not i.closed_at or i.closed_at > as_of:
            continue
        key = f"RC-17:{i.issue_ref}"
        out.population.append(key)
        if not (i.validated_by_audit and i.validated_at and i.validated_at <= as_of):
            out.exceptions.append(_ex(key, i.issue_ref, "audit_issue", i.id, i.governance_group, "Closed without validation by Internal Audit", i.owner_id))
    return out


def rc18_incident_reporting(snap, as_of):
    out = CheckOutcome()
    for i in snap.incidents:
        if i.classification != "Major" or not i.initial_due or i.initial_due.date() > as_of or (as_of - i.initial_due.date()).days > 365:
            continue
        key = f"RC-18:{i.incident_ref}"
        out.population.append(key)
        late = []
        for label, due, sent in (("initial notification", i.initial_due, i.initial_sent),
                                 ("intermediate report", i.intermediate_due, i.intermediate_sent),
                                 ("final report", i.final_due, i.final_sent)):
            if due and due.date() <= as_of and (sent is None or sent > due):
                hrs = ((sent or datetime.combine(as_of, datetime.min.time())) - due).total_seconds() / 3600
                late.append(f"{label} {'not submitted' if sent is None else f'{hrs:.1f}h late'}")
        if late:
            out.exceptions.append(_ex(key, i.incident_ref, "incident", i.id, i.governance_group, "Major incident: " + "; ".join(late),
                                      snap.person_by_title(f"Head of Operational Resilience, {'EMEA Guard Bank SE' if i.governance_group == 'SE' else 'Ireland'}")))
    return out


def rc19_tolerance_actions(snap, as_of):
    out = CheckOutcome()
    fn_by_id = {f.id: f for f in snap.functions}
    for t in snap.tests:
        if t.within_tolerance or t.test_date > as_of - timedelta(days=10):
            continue
        f = fn_by_id[t.function_id]
        key = f"RC-19:{t.test_ref}"
        out.population.append(key)
        acts = [a for a in snap.actions_by_test.get(t.id, []) if a.raised_at <= as_of]
        if not acts:
            out.exceptions.append(_ex(key, t.test_ref, "resilience_test", t.id, f.governance_group,
                                      f"{f.name}: recovery {t.recovery_hours:g}h exceeded the {f.impact_tolerance_hours:g}h impact tolerance with no remediation action",
                                      f.owner_id))
    return out


def rc20_exit_plans(snap, as_of):
    out = CheckOutcome()
    for p in snap.providers:
        if not p.supports_critical:
            continue
        tested = exit_tested_as_of(p, as_of)
        rid = f"RC-20:{p.code}"
        out.population.append(rid)
        if not has_exit_plan_as_of(p, as_of):
            why, fact = "No documented exit plan", "no-plan"
        elif tested is None:
            why, fact = "Exit plan never tested", "untested"
        elif (as_of - tested).days > 365:
            why, fact = f"Exit plan last tested {tested.isoformat()} (over 12 months)", tested.isoformat()
        else:
            continue
        key = f"{rid}|{fact}"
        out.exceptions.append(_ex(key, p.code, "provider", p.id, p.governance_group, f"{p.name}: {why}",
                                  snap.person_by_title(f"Head of Operational Resilience, {'EMEA Guard Bank SE' if p.governance_group == 'SE' else 'Ireland'}")))
    return out


def rc21_strategy(snap, as_of):
    out = CheckOutcome()
    linked = {p.objective_id for p in snap.projects if p.objective_id and p.start_date <= as_of}
    for s in snap.strategies:
        due = s.last_reviewed + timedelta(days=round(30.44 * s.review_months))
        rid = f"RC-21:{s.code}"
        key = f"{rid}|{due.isoformat()}"
        out.population.append(rid)
        if due < as_of:
            out.exceptions.append(_ex(key, s.code, "strategy", s.id, s.governance_group, f"Annual strategy review overdue since {due.isoformat()}", s.owner_id))
        for o in s.objectives:
            k2 = f"RC-21:{o.code}"
            out.population.append(k2)
            if o.id not in linked:
                out.exceptions.append(_ex(k2, o.code, "objective", o.id, s.governance_group,
                                          f"Strategic objective '{o.title}' has no project delivering it", o.owner_id or s.owner_id))
    return out


CHECKS: dict[str, Callable[[GovSnapshot, date], CheckOutcome]] = {
    "RC-01": rc01_packs, "RC-02": rc02_minutes_circulated, "RC-03": rc03_minutes_approved, "RC-04": rc04_quorum,
    "RC-05": rc05_attendance, "RC-06": rc06_terms_of_reference, "RC-07": rc07_action_fields, "RC-08": rc08_escalation,
    "RC-09": rc09_evidence, "RC-10": rc10_extensions, "RC-11": rc11_kpi_complete, "RC-12": rc12_kpi_accuracy,
    "RC-13": rc13_finance, "RC-14": rc14_status_current, "RC-15": rc15_rag_consistency, "RC-16": rc16_audit_due,
    "RC-17": rc17_audit_validated, "RC-18": rc18_incident_reporting, "RC-19": rc19_tolerance_actions,
    "RC-20": rc20_exit_plans, "RC-21": rc21_strategy,
}


def next_action_ref(db: Session, year: int) -> str:
    n = db.execute(select(func.count()).select_from(GovernanceAction)).scalar_one() + 1
    return f"GA-{year}-{n:04d}"


def run_record_checks(db: Session, audit: AuditTrail | None, *, as_of: date, actor: str = "record-checks",
                      now: datetime | None = None, create_actions: bool = True) -> list[RecordCheckResult]:
    """Run every enabled check as of a date, store results, open follow-ups and auto-close resolved ones."""
    now = (now or datetime.combine(as_of, datetime.min.time().replace(hour=19))).replace(microsecond=0)
    snap = load_snapshot(db)
    checks = list(db.execute(select(RecordCheck).where(RecordCheck.enabled.is_(True)).order_by(RecordCheck.code)).scalars())
    open_followups = {a.dedup_key: a for a in snap.actions if a.source == "Record Check" and a.status != "Closed" and a.dedup_key}
    # An exception already followed up (even if acknowledged and closed) is not raised again; keys embed the
    # fact that would make it a new exception (due date, extension count, period), so changes re-raise.
    seen_keys = {a.dedup_key for a in snap.actions if a.source == "Record Check" and a.dedup_key}
    results, created, closed = [], 0, 0
    for c in checks:
        outcome = CHECKS[c.code](snap, as_of)
        pop, exc = set(outcome.population), outcome.exceptions
        n_created = 0
        exc_keys = {e["key"] for e in exc}
        exc_rids = {k.split("|")[0] for k in exc_keys}
        if create_actions:
            for e in exc:
                if e["key"] in seen_keys:
                    continue
                group = e["group"]
                a = GovernanceAction(
                    action_ref=next_action_ref(db, as_of.year), source="Record Check", record_check_code=c.code, dedup_key=e["key"],
                    governance_group=group, title=f"{c.code} {e['ref']}: {c.name}"[:220], description=f"{e['reason']}. {c.follow_up}",
                    owner_id=e.get("owner_id") or snap.secretary(group), priority=c.severity, raised_at=as_of,
                    original_due_date=add_business_days(as_of, 10), due_date=add_business_days(as_of, 10), status="Open",
                    history=[{"date": as_of.isoformat(), "change": "created", "by": actor, "reason": f"Record check {c.code}"}],
                )
                db.add(a)
                db.flush()
                open_followups[e["key"]] = a
                seen_keys.add(e["key"])
                n_created += 1
            for key, a in list(open_followups.items()):
                rid = key.split("|")[0]
                if a.record_check_code == c.code and rid in pop and key not in exc_keys and a.raised_at <= as_of:
                    a.status, a.closed_at = "Closed", as_of
                    a.closure_evidence = (f"Auto-closed: record check {c.code} passed on {as_of.isoformat()}" if rid not in exc_rids
                                          else f"Superseded on {as_of.isoformat()}: the exception changed and was raised again")
                    a.history = [*(a.history or []), {"date": as_of.isoformat(), "change": "status", "from": "Open", "to": "Closed",
                                                      "by": actor, "reason": "Record check passed"}]
                    del open_followups[key]
                    closed += 1
        rate = round(100.0 * (len(pop) - len(exc)) / len(pop), 1) if pop else 100.0
        res = RecordCheckResult(check_id=c.id, as_of=as_of, population=len(pop), exceptions=len(exc), pass_rate=rate,
                                evidence=[{k: v for k, v in e.items() if k != "owner_id"} for e in exc[:300]],
                                actions_created=n_created, run_at=now, run_by=actor)
        db.add(res)
        results.append(res)
        created += n_created
    db.flush()
    if audit:
        audit.record(actor=actor, action="RECORD_CHECKS_COMPLETED", entity_type="RecordCheckRun", entity_id=as_of.isoformat(),
                     details={"checks": len(results), "exceptions": sum(r.exceptions for r in results),
                              "follow_ups_created": created, "follow_ups_auto_closed": closed}, timestamp=now)
    return results


# ------------------------------------------------------------------ action workflow
class ActionError(ValueError):
    pass


ESCALATION_ROUTES = {("Audit", "SE"): "SE-MB", ("Audit", "IE"): "IE-BAC", ("Resilience", "SE"): "SE-ORC", ("Resilience", "IE"): "IE-BRC"}


def escalation_code(source: str, group: str, meeting_forum: GovernanceForum | None = None) -> str:
    """Where an overdue action goes: the parent of the forum that raised it, else a route by source."""
    if meeting_forum is not None:
        return (meeting_forum.parent_forum or meeting_forum).code
    return ESCALATION_ROUTES.get((source, group), TECH_FORUM.get(group, "SE-TF"))


def escalation_forum(db: Session, a: GovernanceAction) -> GovernanceForum | None:
    mf = None
    if a.meeting_id:
        m = db.get(ForumMeeting, a.meeting_id)
        mf = db.get(GovernanceForum, m.forum_id)
    code = escalation_code(a.source, a.governance_group, mf)
    return db.execute(select(GovernanceForum).where(GovernanceForum.code == code)).scalar_one_or_none()


def update_action(db: Session, audit: AuditTrail, a: GovernanceAction, *, changes: dict, actor: str, today: date) -> GovernanceAction:
    """Apply a change with validation; every change lands in the action history and the audit trail."""
    hist = list(a.history or [])
    reason = (changes.get("reason") or "").strip()
    stamp = today.isoformat()
    if "owner_id" in changes and changes["owner_id"] != a.owner_id:
        if not db.get(Stakeholder, changes["owner_id"]):
            raise ActionError("Unknown owner")
        hist.append({"date": stamp, "change": "owner", "from": a.owner_id, "to": changes["owner_id"], "by": actor, "reason": reason})
        a.owner_id = changes["owner_id"]
    if changes.get("due_date") and changes["due_date"] != a.due_date:
        if not reason:
            raise ActionError("A reason is required to change a due date")
        new = changes["due_date"]
        if new < today:
            raise ActionError("A new due date cannot be in the past")
        hist.append({"date": stamp, "change": "due_date", "from": a.due_date.isoformat() if a.due_date else None, "to": new.isoformat(),
                     "by": actor, "reason": reason})
        if a.original_due_date is None:
            a.original_due_date = new
        elif a.due_date is None or new > a.due_date:
            a.extension_count += 1
        a.due_date = new
    if changes.get("rebaseline"):
        if not reason:
            raise ActionError("Record the forum decision that approved the re-baseline")
        hist.append({"date": stamp, "change": "rebaseline", "by": actor, "reason": reason})
    if changes.get("escalate"):
        if a.status == "Closed":
            raise ActionError("A closed action cannot be escalated")
        if a.escalated_at:
            raise ActionError("The action has already been escalated")
        f = escalation_forum(db, a)
        if f is None:
            raise ActionError("No forum to escalate to")
        a.escalated_to_forum_id, a.escalated_at = f.id, today
        hist.append({"date": stamp, "change": "escalated", "to": f.code, "by": actor, "reason": reason or "Overdue action escalated"})
    if changes.get("status") and changes["status"] != a.status:
        new = changes["status"]
        prior_evidence = None
        if new == "Closed":
            given = changes.get("closure_evidence") if "closure_evidence" in changes else a.closure_evidence
            evidence = (given or "").strip()
            if not evidence:
                raise ActionError("Closure evidence is required to close an action")
            a.closure_evidence, a.closed_at = evidence, today
        elif a.status == "Closed":
            if not reason:
                raise ActionError("A reason is required to reopen a closed action")
            prior_evidence, a.closure_evidence, a.closed_at = a.closure_evidence, None, None  # the history keeps it
        entry = {"date": stamp, "change": "status", "from": a.status, "to": new, "by": actor, "reason": reason}
        if prior_evidence:
            entry["evidence"] = prior_evidence
        hist.append(entry)
        a.status = new
    elif (changes.get("closure_evidence") or "").strip():
        a.closure_evidence = changes["closure_evidence"].strip()
        hist.append({"date": stamp, "change": "evidence", "by": actor, "reason": reason or "Closure evidence added"})
    a.history = hist
    audit.record(actor=actor, action="GOVERNANCE_ACTION_UPDATED", entity_type="GovernanceAction", entity_id=a.action_ref,
                 details={k: (v.isoformat() if isinstance(v, date) else v) for k, v in changes.items()})
    return a


def priority_from_rating(rating: str) -> str:
    return rating if rating in PRIORITY_RANK else "Medium"


def objective_rag(o: StrategicObjective) -> str:
    return {"On Track": "Green", "Achieved": "Green", "At Risk": "Amber", "Off Track": "Red"}.get(o.status, "Amber")
