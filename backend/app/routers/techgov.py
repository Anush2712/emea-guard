"""Technology governance API: legal entities, forums and meetings, the action log, KPIs, strategy,
the project portfolio, operational resilience (DORA), audit issues, record checks and reports."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..auth import can_write, get_current_user
from ..database import get_db
from ..engine import dora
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
    TechProject,
    TechStrategy,
)
from ..services import techgov as T
from ..services.audit import AuditTrail

router = APIRouter(prefix="/tech", tags=["technology governance"])
Auth = Depends(get_current_user)


def iso(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v


class Ctx:
    """Lookups shared by the serialisers of one request."""

    def __init__(self, db: Session):
        self.db = db
        self.today = T.reporting_date(db)
        self.people = {p.id: p for p in db.execute(select(Stakeholder)).scalars()}
        self.entities = {e.id: e for e in db.execute(select(LegalEntity)).scalars()}
        self.forums = {f.id: f for f in db.execute(select(GovernanceForum)).scalars()}
        self.meetings = {m.id: m for m in db.execute(select(ForumMeeting)).scalars()}
        self.issues = {i.id: i for i in db.execute(select(AuditIssue)).scalars()}
        self.tests = {t.id: t for t in db.execute(select(ResilienceTest)).scalars()}

    def name(self, pid):
        p = self.people.get(pid)
        return p.name if p else None

    def title(self, pid):
        p = self.people.get(pid)
        return p.title if p else None

    def entity(self, eid):
        e = self.entities.get(eid)
        return e.code if e else None


# ------------------------------------------------------------------ serialisers
def action_row(a: GovernanceAction, c: Ctx) -> dict:
    st = T.action_state(a, c.today)
    m = c.meetings.get(a.meeting_id)
    return {
        "id": a.id, "action_ref": a.action_ref, "source": a.source, "governance_group": a.governance_group,
        "legal_entity": c.entity(a.legal_entity_id), "title": a.title, "description": a.description, "owner_id": a.owner_id,
        "owner": c.name(a.owner_id), "owner_title": c.title(a.owner_id), "priority": a.priority, "raised_at": iso(a.raised_at),
        "original_due_date": iso(a.original_due_date), "due_date": iso(a.due_date), "status": a.status, "closed_at": iso(a.closed_at),
        "closure_evidence": a.closure_evidence, "extension_count": a.extension_count,
        "escalated_to": c.forums[a.escalated_to_forum_id].code if a.escalated_to_forum_id else None, "escalated_at": iso(a.escalated_at),
        "overdue": st["overdue"], "days_overdue": st["days_overdue"], "escalation_due": st["escalation_due"],
        "meeting_id": a.meeting_id, "meeting_ref": m.meeting_ref if m else None,
        "audit_issue_ref": c.issues[a.audit_issue_id].issue_ref if a.audit_issue_id else None,
        "resilience_test_ref": c.tests[a.resilience_test_id].test_ref if a.resilience_test_id else None,
        "record_check_code": a.record_check_code, "history": a.history or [],
    }


def meeting_row(m: ForumMeeting, c: Ctx, n_actions: int | None = None) -> dict:
    f = c.forums[m.forum_id]
    late = T.business_days_between(m.pack_due_date, m.pack_issued_at) if m.pack_issued_at and m.pack_issued_at > m.pack_due_date else 0
    return {
        "id": m.id, "meeting_ref": m.meeting_ref, "forum_id": f.id, "forum_code": f.code, "forum_name": f.name, "forum_type": f.forum_type,
        "governance_group": f.governance_group, "title": m.title, "meeting_date": iso(m.meeting_date), "location": m.location,
        "status": m.status, "pack_due_date": iso(m.pack_due_date), "pack_issued_at": iso(m.pack_issued_at), "pack_version": m.pack_version,
        "pack_late_days": late, "minutes_due_date": iso(m.minutes_due_date), "minutes_circulated_at": iso(m.minutes_circulated_at),
        "minutes_approved_at": iso(m.minutes_approved_at), "quorum_met": m.quorum_met, "agenda_items": len(m.agenda),
        "decisions": sum(1 for e in m.minutes if e.kind == "Decision"), "actions_raised": n_actions,
    }


def kpi_row(k: KpiDefinition, values: list[KpiValue], c: Ctx) -> dict:
    series = {g: [] for g in T.GROUPS}
    for v in sorted(values, key=lambda v: v.period):
        series[v.governance_group].append({"period": v.period, "value": v.value, "rag": v.rag, "submitted_at": iso(v.submitted_at),
                                           "submitted_by": v.submitted_by, "comment": v.comment,
                                           "late": v.submitted_at > T.kpi_deadline(v.period)})
    return {"code": k.code, "name": k.name, "category": k.category, "unit": k.unit, "direction": k.direction, "green": k.green,
            "amber": k.amber, "source": k.source, "derived": k.derived, "owner": c.name(k.owner_id), "description": k.description,
            "series": series}


def exit_status(p: IctThirdParty, today: date) -> str:
    if not p.supports_critical:
        return "Not required"
    if not T.has_exit_plan_as_of(p, today):
        return "No exit plan"
    tested = T.exit_tested_as_of(p, today)
    if tested is None:
        return "Never tested"
    return "Tested" if (today - tested).days <= 365 else "Test overdue"


def project_row(p: TechProject, c: Ctx) -> dict:
    r = T.latest_report(p, c.today)
    ledger = T.ledger_to(p, r.period) if r else T.ledger_to(p, T.period_of(c.today))
    obj = None
    if p.objective_id:
        for s in c.db.execute(select(TechStrategy).options(selectinload(TechStrategy.objectives))).scalars():
            obj = next((o for o in s.objectives if o.id == p.objective_id), obj)
    latest = None
    if r:
        latest = {"period": r.period, "report_date": iso(r.report_date), "rag_overall": r.rag_overall, "rag_schedule": r.rag_schedule,
                  "rag_budget": r.rag_budget, "rag_scope": r.rag_scope, "forecast_k": r.forecast_k, "actuals_to_date_k": r.actuals_to_date_k,
                  "forecast_end": iso(r.forecast_end), "percent_complete": r.percent_complete, "summary": r.summary}
    return {
        "id": p.id, "code": p.code, "name": p.name, "description": p.description, "governance_group": p.governance_group,
        "legal_entity": c.entity(p.legal_entity_id), "objective_code": obj.code if obj else None, "objective_title": obj.title if obj else None,
        "business_sponsor": c.name(p.business_sponsor_id), "tech_lead": c.name(p.tech_lead_id), "product_owner": c.name(p.product_owner_id),
        "finance_partner": c.name(p.finance_partner_id), "phase": p.phase, "regulatory_driver": p.regulatory_driver, "budget_k": p.budget_k,
        "start_date": iso(p.start_date), "planned_end": iso(p.planned_end), "latest": latest, "ledger_to_date_k": ledger,
        "reconciliation_variance_pct": round(100 * (r.actuals_to_date_k - ledger) / ledger, 1) if r and ledger else None,
        "history": [{"period": x.period, "rag_overall": x.rag_overall, "forecast_k": x.forecast_k, "actuals_to_date_k": x.actuals_to_date_k,
                     "ledger_k": T.ledger_to(p, x.period), "percent_complete": x.percent_complete}
                    for x in p.reports if x.report_date <= c.today],
    }


def incident_row(i: IctIncident, c: Ctx, fn_codes: dict[int, str]) -> dict:
    return {
        "id": i.id, "incident_ref": i.incident_ref, "title": i.title, "governance_group": i.governance_group,
        "legal_entity": c.entity(i.legal_entity_id), "function_code": fn_codes.get(i.function_id), "detected_at": iso(i.detected_at),
        "classified_at": iso(i.classified_at), "resolved_at": iso(i.resolved_at), "critical_service": i.critical_service,
        "clients_affected": i.clients_affected, "clients_pct": i.clients_pct, "counterparts_pct": i.counterparts_pct,
        "transactions_pct": i.transactions_pct, "reputational": i.reputational, "duration_hours": i.duration_hours,
        "downtime_hours": i.downtime_hours, "member_states": i.member_states, "data_loss": i.data_loss, "malicious_access": i.malicious_access,
        "economic_impact_eur": i.economic_impact_eur, "classification": i.classification, "criteria_met": i.criteria_met,
        "initial_due": iso(i.initial_due), "initial_sent": iso(i.initial_sent), "intermediate_due": iso(i.intermediate_due),
        "intermediate_sent": iso(i.intermediate_sent), "final_due": iso(i.final_due), "final_sent": iso(i.final_sent),
        "initial_on_time": (i.initial_sent <= i.initial_due) if i.initial_sent and i.initial_due else None,
        "root_cause": i.root_cause, "status": i.status,
    }


def issue_row(i: AuditIssue, c: Ctx) -> dict:
    due = T._issue_due(i)
    open_ = not i.closed_at
    return {
        "id": i.id, "issue_ref": i.issue_ref, "title": i.title, "description": i.description, "source": i.source, "rating": i.rating,
        "governance_group": i.governance_group, "legal_entity": c.entity(i.legal_entity_id), "raised_date": iso(i.raised_date),
        "original_due": iso(i.original_due), "revised_due": iso(i.revised_due), "extension_approved": i.extension_approved,
        "effective_due": iso(due), "owner": c.name(i.owner_id), "status": i.status, "closed_at": iso(i.closed_at),
        "validated_by_audit": i.validated_by_audit, "validated_at": iso(i.validated_at), "past_due": open_ and due < c.today,
        "days_to_due": (due - c.today).days if open_ else None,
        "actions": [{"action_ref": a.action_ref, "title": a.title, "status": a.status, "due_date": iso(a.due_date),
                     "overdue": T.action_state(a, c.today)["overdue"], "owner": c.name(a.owner_id)} for a in i.actions],
    }


# ------------------------------------------------------------------ overview
@router.get("/summary", summary="Technology governance overview for the reporting date")
def summary(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    today = c.today
    snap = T.load_snapshot(db)
    periods = sorted({v.period for v in snap.kpi_values if v.submitted_at <= today})
    latest = periods[-1] if periods else None
    scorecard, rag_counts = {}, {}
    for g in T.GROUPS:
        rows = []
        for k in snap.kpis:
            trend = [{"period": p, "value": snap.values[(k.id, g, p)].value, "rag": snap.values[(k.id, g, p)].rag}
                     for p in periods if (k.id, g, p) in snap.values]
            cur = snap.values.get((k.id, g, latest))
            prev = snap.values.get((k.id, g, T.prev_period(latest))) if latest else None
            rows.append({"code": k.code, "name": k.name, "category": k.category, "unit": k.unit, "direction": k.direction,
                         "green": k.green, "amber": k.amber, "derived": k.derived, "value": cur.value if cur else None,
                         "rag": cur.rag if cur else None, "prev_value": prev.value if prev else None, "trend": trend})
        scorecard[g] = rows
        rag_counts[g] = {r: sum(1 for x in rows if x["rag"] == r) for r in ("Green", "Amber", "Red")}
    acts = [a for a in snap.actions]
    open_ = [a for a in acts if a.status != "Closed"]
    states = {a.id: T.action_state(a, today) for a in open_}
    by_group = {g: {"open": sum(1 for a in open_ if a.governance_group == g),
                    "overdue": sum(1 for a in open_ if a.governance_group == g and states[a.id]["overdue"])} for g in T.GROUPS}
    upcoming = sorted([m for m in snap.meetings if m.meeting_date >= today], key=lambda m: m.meeting_date)[:6]
    portfolio = {}
    for g in T.GROUPS:
        reps = [(p, T.latest_report(p, today)) for p in snap.projects if p.governance_group == g]
        reps = [(p, r) for p, r in reps if r and r.percent_complete < 100]
        budget = sum(p.budget_k for p, _ in reps)
        forecast = sum(r.forecast_k for _, r in reps)
        portfolio[g] = {"projects": len(reps), **{x.lower(): sum(1 for _, r in reps if r.rag_overall == x) for x in ("Green", "Amber", "Red")},
                        "budget_k": round(budget, 1), "forecast_k": round(forecast, 1),
                        "actuals_k": round(sum(r.actuals_to_date_k for _, r in reps), 1),
                        "variance_pct": round(100 * (forecast - budget) / budget, 1) if budget else 0}
    ytd = date(today.year, 1, 1)
    incs = [i for i in snap.incidents if ytd <= i.detected_at.date() <= today]
    majors = [i for i in incs if i.classification == "Major"]
    tests = [t for t in snap.tests if ytd <= t.test_date <= today]
    crit = [p for p in snap.providers if p.supports_critical]
    issues_open = [i for i in snap.issues if not i.closed_at]
    runs = db.execute(select(RecordCheckResult.as_of, RecordCheckResult.population, RecordCheckResult.exceptions)).all()
    by_run: dict[date, list[int]] = {}
    for as_of, pop, exc in runs:
        agg = by_run.setdefault(as_of, [0, 0])
        agg[0] += pop
        agg[1] += exc
    trend = [{"as_of": iso(d), "population": p, "exceptions": e, "pass_rate": round(100 * (p - e) / p, 1) if p else 100.0}
             for d, (p, e) in sorted(by_run.items())]
    return {
        "reporting_date": iso(today), "groups": T.GROUPS, "kpi_period": latest, "scorecard": scorecard, "rag_counts": rag_counts,
        "actions": {"open": len(open_), "overdue": sum(1 for s in states.values() if s["overdue"]),
                    "escalation_due": sum(1 for s in states.values() if s["escalation_due"]),
                    "escalated_open": sum(1 for a in open_ if a.escalated_at), "total": len(acts),
                    "closed_30d": sum(1 for a in acts if a.closed_at and today - timedelta(days=30) < a.closed_at <= today),
                    "by_source": {s: sum(1 for a in open_ if a.source == s) for s in ("Forum", "Audit", "Resilience", "Record Check", "Strategy")},
                    "by_group": by_group},
        "next_meetings": [meeting_row(m, c) for m in upcoming],
        "portfolio": portfolio,
        "resilience": {"incidents_ytd": len(incs), "major_incidents_ytd": len(majors),
                       "late_notifications": sum(1 for i in majors if i.initial_sent and i.initial_due and i.initial_sent > i.initial_due),
                       "tests_ytd": len(tests), "tolerance_breaches_ytd": sum(1 for t in tests if not t.within_tolerance),
                       "providers_critical": len(crit), "providers_exit_tested": sum(1 for p in crit if exit_status(p, today) == "Tested")},
        "audit": {"open": len(issues_open), "past_due": sum(1 for i in issues_open if T._issue_due(i) < today),
                  "pending_validation": sum(1 for i in issues_open if i.status == "Pending Validation"),
                  "critical_high_open": sum(1 for i in issues_open if i.rating in ("Critical", "High"))},
        "record_checks": {"latest_as_of": trend[-1]["as_of"] if trend else None, "pass_rate": trend[-1]["pass_rate"] if trend else None,
                          "exceptions": trend[-1]["exceptions"] if trend else 0, "records_tested": trend[-1]["population"] if trend else 0,
                          "open_follow_ups": sum(1 for a in open_ if a.source == "Record Check"), "trend": trend},
    }


@router.get("/entities")
def entities(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    forums_by_entity: dict[int, list[str]] = {}
    for f in c.forums.values():
        forums_by_entity.setdefault(f.legal_entity_id, []).append(f.code)
    rows = []
    for e in sorted(c.entities.values(), key=lambda e: e.id):
        rows.append({"id": e.id, "code": e.code, "name": e.name, "short_name": e.short_name, "entity_type": e.entity_type,
                     "jurisdiction": e.jurisdiction.code, "parent_code": c.entity(e.parent_id), "governance_group": e.governance_group,
                     "regulators": e.regulators, "regulated": e.regulated, "dora_in_scope": e.dora_in_scope, "description": e.description,
                     "head_of_technology": c.name(e.head_of_technology_id),
                     "forums": sorted(forums_by_entity.get(e.id, []))})
    return rows


# ------------------------------------------------------------------ forums and meetings
@router.get("/forums")
def forums(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    meetings = list(db.execute(select(ForumMeeting).options(selectinload(ForumMeeting.attendance)).order_by(ForumMeeting.meeting_date)).scalars())
    open_actions = list(db.execute(select(GovernanceAction).where(GovernanceAction.status != "Closed")).scalars())
    out = []
    for f in db.execute(select(GovernanceForum).options(selectinload(GovernanceForum.members)).order_by(GovernanceForum.id)).scalars():
        ms = [m for m in meetings if m.forum_id == f.id]
        held = [m for m in ms if m.meeting_date <= c.today and m.attendance]
        nxt = next((m for m in ms if m.meeting_date >= c.today), None)
        members = []
        for mem in f.members:
            seen = [a.status for m in held for a in m.attendance if a.stakeholder_id == mem.stakeholder_id]
            members.append({"stakeholder_id": mem.stakeholder_id, "name": c.name(mem.stakeholder_id), "title": c.title(mem.stakeholder_id),
                            "role": mem.role, "voting": mem.voting,
                            "attendance_pct": round(100 * sum(1 for s in seen if s in ("Present", "Delegate")) / len(seen)) if seen else None})
        mids = {m.id for m in ms}
        out.append({
            "id": f.id, "code": f.code, "name": f.name, "forum_type": f.forum_type, "governance_group": f.governance_group,
            "legal_entity": c.entity(f.legal_entity_id), "chair": c.name(f.chair_id), "secretary": c.name(f.secretary_id),
            "frequency": f.frequency, "quorum": f.quorum, "parent_forum": c.forums[f.parent_forum_id].code if f.parent_forum_id else None,
            "purpose": f.purpose, "tor_last_reviewed": iso(f.tor_last_reviewed),
            "tor_review_due": iso(f.tor_last_reviewed + timedelta(days=round(30.44 * f.tor_review_months))),
            "pack_lead_days": f.pack_lead_days, "minutes_days": f.minutes_days, "members": members, "meetings_held": len(held),
            "next_meeting": {"id": nxt.id, "meeting_ref": nxt.meeting_ref, "meeting_date": iso(nxt.meeting_date), "status": nxt.status,
                             "pack_due_date": iso(nxt.pack_due_date)} if nxt else None,
            "open_actions": sum(1 for a in open_actions if a.meeting_id in mids),
        })
    return out


def _meetings_query():
    return select(ForumMeeting).options(selectinload(ForumMeeting.agenda), selectinload(ForumMeeting.minutes),
                                        selectinload(ForumMeeting.attendance)).order_by(ForumMeeting.meeting_date, ForumMeeting.id)


@router.get("/meetings")
def meetings(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    counts: dict[int, int] = {}
    for (mid,) in db.execute(select(GovernanceAction.meeting_id).where(GovernanceAction.meeting_id.isnot(None))).all():
        counts[mid] = counts.get(mid, 0) + 1
    return [meeting_row(m, c, counts.get(m.id, 0)) for m in db.execute(_meetings_query()).scalars()]


def meeting_detail(db: Session, meeting_id: int) -> dict:
    c = Ctx(db)
    m = db.execute(_meetings_query().where(ForumMeeting.id == meeting_id)).scalar_one_or_none()
    if not m:
        raise HTTPException(404, "Unknown meeting")
    f = c.forums[m.forum_id]
    voting = {mem.stakeholder_id: (mem.role, mem.voting) for mem in f.members}
    acts = list(db.execute(select(GovernanceAction).where(GovernanceAction.meeting_id == m.id).order_by(GovernanceAction.id)).scalars())
    siblings = sorted([x for x in c.meetings.values() if x.forum_id == f.id], key=lambda x: x.meeting_date)
    i = siblings.index(next(x for x in siblings if x.id == m.id))
    clock = datetime.combine(m.meeting_date, datetime.min.time()).replace(hour=10)
    agenda = []
    for item in m.agenda:
        agenda.append({"id": item.id, "seq": item.seq, "title": item.title, "item_type": item.item_type, "topic": item.topic,
                       "presenter": c.name(item.presenter_id), "paper_ref": item.paper_ref, "duration_minutes": item.duration_minutes,
                       "start_time": clock.strftime("%H:%M")})
        clock += timedelta(minutes=item.duration_minutes)
    seq_by_item = {item.id: item.seq for item in m.agenda}
    return {
        **meeting_row(m, c, len(acts)),
        "agenda": agenda,
        "attendance": [{"name": c.name(a.stakeholder_id), "title": c.title(a.stakeholder_id), "status": a.status,
                        "role": voting.get(a.stakeholder_id, ("Attendee", False))[0], "voting": voting.get(a.stakeholder_id, ("", False))[1]}
                       for a in m.attendance],
        "minutes": [{"kind": e.kind, "text": e.text, "decision_ref": e.decision_ref, "agenda_seq": seq_by_item.get(e.agenda_item_id)}
                    for e in m.minutes],
        "actions": [action_row(a, c) for a in acts],
        "previous_meeting_ref": siblings[i - 1].meeting_ref if i > 0 else None,
        "next_meeting_ref": siblings[i + 1].meeting_ref if i + 1 < len(siblings) else None,
        "chair": c.name(f.chair_id), "secretary": c.name(f.secretary_id), "quorum": f.quorum,
    }


@router.get("/meetings/{meeting_id}")
def get_meeting(meeting_id: int, db: Session = Depends(get_db), _=Auth):
    return meeting_detail(db, meeting_id)


def _today(db: Session) -> date:
    return max(date.today(), T.reporting_date(db))


@router.post("/meetings/{meeting_id}/issue-pack", summary="Record that the meeting pack was issued")
def issue_pack(meeting_id: int, db: Session = Depends(get_db), user=Depends(can_write)):
    m = db.get(ForumMeeting, meeting_id)
    if not m:
        raise HTTPException(404, "Unknown meeting")
    if m.status not in ("Scheduled", "Pack Issued"):
        raise HTTPException(409, "The meeting has already been held")
    today = _today(db)
    m.pack_version = "v1.0" if not m.pack_issued_at else f"v1.{int((m.pack_version or 'v1.0').split('.')[-1]) + 1}"
    m.pack_issued_at, m.status = today, "Pack Issued"
    AuditTrail(db).record(actor=user.username, action="MEETING_PACK_ISSUED", entity_type="ForumMeeting", entity_id=m.meeting_ref,
                          details={"version": m.pack_version, "due": iso(m.pack_due_date), "late": today > m.pack_due_date})
    db.commit()
    return meeting_detail(db, meeting_id)


@router.post("/meetings/{meeting_id}/circulate-minutes", summary="Record that draft minutes were circulated")
def circulate_minutes(meeting_id: int, db: Session = Depends(get_db), user=Depends(can_write)):
    m = db.get(ForumMeeting, meeting_id)
    if not m:
        raise HTTPException(404, "Unknown meeting")
    if m.status not in ("Held",):
        raise HTTPException(409, "Minutes can only be circulated for a held meeting awaiting approval")
    m.minutes_circulated_at = _today(db)
    AuditTrail(db).record(actor=user.username, action="MINUTES_CIRCULATED", entity_type="ForumMeeting", entity_id=m.meeting_ref)
    db.commit()
    return meeting_detail(db, meeting_id)


@router.post("/meetings/{meeting_id}/approve-minutes", summary="Record approval of the minutes")
def approve_minutes(meeting_id: int, db: Session = Depends(get_db), user=Depends(can_write)):
    m = db.get(ForumMeeting, meeting_id)
    if not m:
        raise HTTPException(404, "Unknown meeting")
    if m.status != "Held" or not m.minutes_circulated_at:
        raise HTTPException(409, "Minutes must be circulated before they can be approved")
    m.minutes_approved_at, m.status = _today(db), "Minutes Approved"
    AuditTrail(db).record(actor=user.username, action="MINUTES_APPROVED", entity_type="ForumMeeting", entity_id=m.meeting_ref)
    db.commit()
    return meeting_detail(db, meeting_id)


# ------------------------------------------------------------------ action log
@router.get("/actions")
def actions(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    return [action_row(a, c) for a in db.execute(select(GovernanceAction).order_by(GovernanceAction.raised_at.desc(),
                                                                                    GovernanceAction.id.desc())).scalars()]


class ActionIn(BaseModel):
    governance_group: Literal["SE", "IE"]
    title: str = Field(min_length=5, max_length=220)
    description: str = ""
    owner_id: int
    due_date: date
    priority: Literal["Critical", "High", "Medium", "Low"] = "Medium"
    source: Literal["Forum", "Audit", "Resilience", "Strategy"] = "Forum"
    meeting_id: int | None = None


class ActionPatch(BaseModel):
    status: Literal["Open", "In Progress", "Closed"] | None = None
    owner_id: int | None = None
    due_date: date | None = None
    closure_evidence: str | None = None
    escalate: bool = False
    rebaseline: bool = False
    reason: str | None = None


@router.post("/actions", status_code=201, summary="Raise an action in the action log")
def create_action(body: ActionIn, db: Session = Depends(get_db), user=Depends(can_write)):
    if not db.get(Stakeholder, body.owner_id):
        raise HTTPException(422, "Unknown owner")
    if body.meeting_id:
        m = db.get(ForumMeeting, body.meeting_id)
        if not m:
            raise HTTPException(422, "Unknown meeting")
        if db.get(GovernanceForum, m.forum_id).governance_group != body.governance_group:
            raise HTTPException(422, "The meeting belongs to the other governance group")
    today = _today(db)
    a = GovernanceAction(action_ref=T.next_action_ref(db, today.year), source=body.source, governance_group=body.governance_group,
                         title=body.title, description=body.description, owner_id=body.owner_id, priority=body.priority, raised_at=today,
                         original_due_date=body.due_date, due_date=body.due_date, status="Open", extension_count=0,
                         meeting_id=body.meeting_id, history=[{"date": today.isoformat(), "change": "created", "by": user.username,
                                                               "reason": "Raised in the platform"}])
    db.add(a)
    db.flush()
    AuditTrail(db).record(actor=user.username, action="GOVERNANCE_ACTION_CREATED", entity_type="GovernanceAction", entity_id=a.action_ref,
                          details={"owner_id": a.owner_id, "due": iso(a.due_date), "group": a.governance_group})
    db.commit()
    return action_row(a, Ctx(db))


@router.patch("/actions/{action_id}", summary="Update an action (status, owner, due date, evidence, escalation, re-baseline)")
def patch_action(action_id: int, body: ActionPatch, db: Session = Depends(get_db), user=Depends(can_write)):
    a = db.get(GovernanceAction, action_id)
    if not a:
        raise HTTPException(404, "Unknown action")
    try:
        T.update_action(db, AuditTrail(db), a, changes=body.model_dump(exclude_none=True, exclude_defaults=True) | (
            {"reason": body.reason} if body.reason else {}), actor=user.username, today=_today(db))
    except T.ActionError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    db.commit()
    return action_row(a, Ctx(db))


# ------------------------------------------------------------------ KPIs, strategy, portfolio
@router.get("/kpis")
def kpis(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    values = [v for v in db.execute(select(KpiValue)).scalars() if v.submitted_at <= max(c.today, date.today())]
    by_kpi: dict[int, list[KpiValue]] = {}
    for v in values:
        by_kpi.setdefault(v.kpi_id, []).append(v)
    return {"periods": sorted({v.period for v in values}),
            "definitions": [kpi_row(k, by_kpi.get(k.id, []), c) for k in db.execute(select(KpiDefinition).order_by(KpiDefinition.code)).scalars()]}


@router.get("/strategy")
def strategy(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    projects = list(db.execute(select(TechProject)).scalars())
    out = []
    for s in db.execute(select(TechStrategy).options(selectinload(TechStrategy.objectives)).order_by(TechStrategy.id)).scalars():
        objs = []
        for o in s.objectives:
            span = (o.target - o.baseline) or 1
            objs.append({"code": o.code, "pillar": o.pillar, "title": o.title, "metric": o.metric, "unit": o.unit, "direction": o.direction,
                         "baseline": o.baseline, "current": o.current, "target": o.target, "target_date": iso(o.target_date),
                         "owner": c.name(o.owner_id), "status": o.status, "rag": T.objective_rag(o),
                         "progress_pct": max(0, min(100, round(100 * (o.current - o.baseline) / span))),
                         "projects": sorted(p.code for p in projects if p.objective_id == o.id), "last_updated": iso(o.last_updated)})
        out.append({"code": s.code, "name": s.name, "governance_group": s.governance_group, "legal_entity": c.entity(s.legal_entity_id),
                    "horizon": s.horizon, "version": s.version, "approved_by": c.forums[s.approved_by_forum_id].code if s.approved_by_forum_id else None,
                    "approved_at": iso(s.approved_at), "last_reviewed": iso(s.last_reviewed),
                    "review_due": iso(s.last_reviewed + timedelta(days=round(30.44 * s.review_months))), "owner": c.name(s.owner_id),
                    "summary": s.summary, "objectives": objs})
    return out


@router.get("/projects")
def projects(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    q = select(TechProject).options(selectinload(TechProject.reports), selectinload(TechProject.finance)).order_by(TechProject.code)
    return [project_row(p, c) for p in db.execute(q).scalars()]


# ------------------------------------------------------------------ operational resilience
@router.get("/resilience")
def resilience(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    fns = list(db.execute(select(CriticalFunction).order_by(CriticalFunction.code)).scalars())
    fn_codes = {f.id: f.code for f in fns}
    tests = list(db.execute(select(ResilienceTest).order_by(ResilienceTest.test_date)).scalars())
    acts = list(db.execute(select(GovernanceAction).where(GovernanceAction.resilience_test_id.isnot(None))).scalars())
    out_fns = []
    for f in fns:
        ft = [t for t in tests if t.function_id == f.id]
        last = ft[-1] if ft else None
        out_fns.append({"code": f.code, "name": f.name, "governance_group": f.governance_group, "legal_entity": c.entity(f.legal_entity_id),
                        "description": f.description, "impact_tolerance_hours": f.impact_tolerance_hours, "owner": c.name(f.owner_id),
                        "supporting_services": f.supporting_services, "last_mapping_review": iso(f.last_mapping_review), "tests": len(ft),
                        "breaches": sum(1 for t in ft if not t.within_tolerance),
                        "last_test": {"test_ref": last.test_ref, "test_date": iso(last.test_date), "recovery_hours": last.recovery_hours,
                                      "within_tolerance": last.within_tolerance} if last else None})
    fn_by_id = {f.id: f for f in fns}
    return {
        "functions": out_fns,
        "tests": [{"test_ref": t.test_ref, "function_code": fn_codes[t.function_id], "function_name": fn_by_id[t.function_id].name,
                   "governance_group": fn_by_id[t.function_id].governance_group, "test_date": iso(t.test_date), "scenario": t.scenario,
                   "test_type": t.test_type, "recovery_hours": t.recovery_hours, "tolerance_hours": fn_by_id[t.function_id].impact_tolerance_hours,
                   "within_tolerance": t.within_tolerance, "findings": t.findings,
                   "actions": [a.action_ref for a in acts if a.resilience_test_id == t.id]} for t in tests],
        "incidents": [incident_row(i, c, fn_codes) for i in db.execute(select(IctIncident).order_by(IctIncident.detected_at.desc())).scalars()],
        "providers": [{"code": p.code, "name": p.name, "service": p.service, "provider_type": p.provider_type, "governance_group": p.governance_group,
                       "supports_critical": p.supports_critical, "functions": p.functions, "contract_ref": p.contract_ref,
                       "contract_end": iso(p.contract_end), "data_locations": p.data_locations, "substitutability": p.substitutability,
                       "exit_plan": p.exit_plan, "exit_plan_since": iso(p.exit_plan_since), "exit_tests": p.exit_tests,
                       "exit_plan_tested_at": iso(p.exit_plan_tested_at), "exit_status": exit_status(p, c.today),
                       "last_assessment": iso(p.last_assessment), "risk_rating": p.risk_rating, "intra_group": p.intra_group}
                      for p in db.execute(select(IctThirdParty).order_by(IctThirdParty.code)).scalars()],
    }


class IncidentIn(BaseModel):
    critical_service: bool
    clients_affected: int = Field(0, ge=0)
    clients_pct: float = Field(0, ge=0, le=100)
    counterparts_pct: float = Field(0, ge=0, le=100)
    transactions_pct: float = Field(0, ge=0, le=100)
    reputational: bool = False
    duration_hours: float = Field(0, ge=0)
    downtime_hours: float = Field(0, ge=0)
    member_states: int = Field(1, ge=0, le=30)
    data_loss: bool = False
    malicious_access: bool = False
    economic_impact_eur: float = Field(0, ge=0)
    detected_at: datetime | None = None
    classified_at: datetime | None = None


@router.post("/dora/classify", summary="Classify an ICT-related incident with the DORA criteria (pure, nothing stored)")
def classify_incident(body: IncidentIn, _=Auth):
    facts = dora.IncidentFacts(**body.model_dump(exclude={"detected_at", "classified_at"}))
    c = dora.classify(facts)
    deadlines = None
    if c.major:
        det = body.detected_at or datetime.now(timezone.utc).replace(tzinfo=None).replace(microsecond=0)
        cls = body.classified_at or det
        deadlines = {k: iso(v) for k, v in dora.deadlines(det, cls).items()}
    return {"major": c.major, "gate_met": c.gate_met, "route": c.route, "criteria_met": c.criteria_met,
            "criteria_labels": [dora.CRITERIA_LABELS[x] for x in c.criteria_met], "reasons": c.reasons, "deadlines": deadlines}


# ------------------------------------------------------------------ audit issues and record checks
@router.get("/audit-issues")
def audit_issues(db: Session = Depends(get_db), _=Auth):
    c = Ctx(db)
    q = select(AuditIssue).options(selectinload(AuditIssue.actions)).order_by(AuditIssue.raised_date.desc())
    return [issue_row(i, c) for i in db.execute(q).scalars()]


@router.get("/record-checks")
def record_checks(db: Session = Depends(get_db), _=Auth):
    today = T.reporting_date(db)
    results = list(db.execute(select(RecordCheckResult).order_by(RecordCheckResult.as_of, RecordCheckResult.id)).scalars())
    by_check: dict[int, list[RecordCheckResult]] = {}
    for r in results:
        by_check.setdefault(r.check_id, []).append(r)
    runs: dict[date, list[int]] = {}
    for r in results:
        agg = runs.setdefault(r.as_of, [0, 0, 0])
        agg[0] += r.population
        agg[1] += r.exceptions
        agg[2] += r.actions_created
    checks = []
    for k in db.execute(select(RecordCheck).order_by(RecordCheck.code)).scalars():
        hist = by_check.get(k.id, [])
        last = hist[-1] if hist else None
        checks.append({"code": k.code, "name": k.name, "area": k.area, "severity": k.severity, "description": k.description,
                       "follow_up": k.follow_up, "enabled": k.enabled,
                       "latest": {"as_of": iso(last.as_of), "population": last.population, "exceptions": last.exceptions,
                                  "pass_rate": last.pass_rate, "actions_created": last.actions_created, "evidence": last.evidence} if last else None,
                       "history": [{"as_of": iso(h.as_of), "population": h.population, "exceptions": h.exceptions, "pass_rate": h.pass_rate}
                                   for h in hist]})
    open_fu = db.execute(select(GovernanceAction).where(GovernanceAction.source == "Record Check", GovernanceAction.status != "Closed")).scalars().all()
    return {"reporting_date": iso(today), "checks": checks,
            "runs": [{"as_of": iso(d), "population": p, "exceptions": e, "actions_created": a,
                      "pass_rate": round(100 * (p - e) / p, 1) if p else 100.0} for d, (p, e, a) in sorted(runs.items())],
            "open_follow_ups": len(open_fu)}


class RunIn(BaseModel):
    as_of: date | None = None


@router.post("/record-checks/run", summary="Run every record check now; opens follow-up actions for new exceptions")
def run_checks(body: RunIn, db: Session = Depends(get_db), user=Depends(can_write)):
    as_of = body.as_of or _today(db)
    if as_of > date.today() + timedelta(days=1):
        raise HTTPException(422, "as_of cannot be in the future")
    db.execute(RecordCheckResult.__table__.delete().where(RecordCheckResult.as_of == as_of))
    res = T.run_record_checks(db, AuditTrail(db), as_of=as_of, actor=user.username, now=datetime.now(timezone.utc).replace(tzinfo=None))
    db.commit()
    pop = sum(r.population for r in res)
    exc = sum(r.exceptions for r in res)
    return {"as_of": iso(as_of), "checks": len(res), "records_tested": pop, "exceptions": exc,
            "follow_ups_created": sum(r.actions_created for r in res), "pass_rate": round(100 * (pop - exc) / pop, 1) if pop else 100.0}


# ------------------------------------------------------------------ reports
@router.get("/meetings/{meeting_id}/pack.html", response_class=HTMLResponse, summary="Generated meeting pack (print-ready HTML)")
def meeting_pack(meeting_id: int, db: Session = Depends(get_db), _=Auth):
    from ..services import techgov_reports as rep
    m = db.get(ForumMeeting, meeting_id)
    if not m:
        raise HTTPException(404, "Unknown meeting")
    return HTMLResponse(rep.meeting_pack_html(db, meeting_id),
                        headers={"Content-Disposition": f'attachment; filename="pack-{m.meeting_ref}.html"'})


@router.get("/meetings/{meeting_id}/minutes.html", response_class=HTMLResponse, summary="Minutes of a held meeting (HTML)")
def meeting_minutes(meeting_id: int, db: Session = Depends(get_db), _=Auth):
    from ..services import techgov_reports as rep
    m = db.get(ForumMeeting, meeting_id)
    if not m:
        raise HTTPException(404, "Unknown meeting")
    if m.status in ("Scheduled", "Pack Issued"):
        raise HTTPException(409, "The meeting has not been held yet")
    return HTMLResponse(rep.minutes_html(db, meeting_id),
                        headers={"Content-Disposition": f'attachment; filename="minutes-{m.meeting_ref}.html"'})


@router.get("/reports/board-paper.html", response_class=HTMLResponse, summary="Quarterly technology update for the board")
def board_paper(group: Literal["SE", "IE"] = Query("IE"), db: Session = Depends(get_db), _=Auth):
    from ..services import techgov_reports as rep
    return HTMLResponse(rep.board_paper_html(db, group),
                        headers={"Content-Disposition": f'attachment; filename="board-technology-update-{group}.html"'})


@router.get("/reports/governance-workbook.xlsx", summary="Technology governance workbook (Excel)")
def workbook(db: Session = Depends(get_db), _=Auth):
    from ..services import techgov_reports as rep
    return Response(rep.governance_workbook_xlsx(db), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="technology-governance-workbook.xlsx"'})
