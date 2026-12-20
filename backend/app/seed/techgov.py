"""Technology governance seed: a year of synthetic legal-entity technology governance.

Builds the reference data, then generates 2026 for two governance groups (the SE and Ireland):
forum calendars with packs, attendance, minutes and decisions; actions raised at meetings, from audit
issues and from resilience tests; project status reports and Finance ledger actuals; ICT incidents
classified with the DORA engine; KPI submissions; and finally REPLAYS the record checks at every month
end, with the governance team fixing or acknowledging a share of the follow-ups between runs.

Defects are injected on purpose (late packs, a meeting without quorum, actions without evidence, KPI
transcription errors, reconciliation breaks, an untested exit plan...) so the record checks have real
discrepancies to find. Deterministic: a fixed seed gives identical data on SQLite and PostgreSQL.
"""
from __future__ import annotations

import random
import unicodedata
from datetime import date, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..engine import dora
from ..models import (
    AgendaItem,
    AuditIssue,
    CriticalFunction,
    FinanceActual,
    ForumMeeting,
    ForumMember,
    GovernanceAction,
    GovernanceForum,
    IctIncident,
    IctThirdParty,
    Jurisdiction,
    KpiDefinition,
    KpiValue,
    LegalEntity,
    MeetingAttendance,
    MinuteEntry,
    ProjectStatusReport,
    RecordCheck,
    ResilienceTest,
    Stakeholder,
    StrategicObjective,
    TechProject,
    TechStrategy,
)
from ..services import techgov as T
from ..services.audit import AuditTrail
from . import techgov_reference as R

YEAR = 2026
LAST_REPORTED_PERIOD = "2026-10"  # monthly reports and ledger postings are complete to October at the snapshot date

PRESENTERS = {
    "SE": {"Minutes": "Lea Wagner", "KPIs": "Tobias Brandl", "Portfolio": "Ruth Becker", "Resilience": "Annika Vogt",
           "Cyber": "Elif Demir", "Audit": "Johanna Fischer", "ThirdParty": "Annika Vogt", "Strategy": "Katharina Lenz"},
    "IE": {"Minutes": "Aisling Murphy", "KPIs": "Ronan Hughes", "Portfolio": "Colm Duffy", "Resilience": "Patrick Lynch",
           "Cyber": "Eoin Gallagher", "Audit": "Mairead Walsh", "ThirdParty": "Patrick Lynch", "Strategy": "Declan O'Connor"},
}

DECISIONS = {
    "SE": [
        ("Q{q} technology update for the Management Board", "Approved the Q{q} technology update paper for submission to the SE Management Board."),
        ("Risk acceptance: end-of-life database servers (Paris)", "Approved a time-bound risk acceptance for end-of-life database servers in the Paris Branch until 31 March 2027, with compensating controls."),
        ("Threat-led penetration testing scope", "Endorsed the threat-led penetration testing scope for the critical or important functions, for submission to the competent authority."),
        ("Impact tolerance for payment processing", "Endorsed a 4-hour impact tolerance for payment processing, for approval by the Operational Resilience Committee."),
        ("Closure of the register of information automation project", "Approved closure of TP-SE-03; benefits tracking handed to the business owner."),
        ("Cloud migration wave 3 business case", "Approved the cloud migration wave 3 business case for Finance review."),
        ("Mainframe batch modernisation re-plan", "Approved the TP-SE-05 re-plan with a revised forecast, subject to Finance confirming funding."),
        ("ICT third-party concentration risk assessment", "Endorsed the ICT third-party concentration risk assessment."),
        ("Exception: vulnerability SLA for legacy trading servers", "Approved a 60-day exception for legacy trading servers with additional network isolation."),
        ("Privileged access management go-live", "Approved go-live of the privileged access vault for production databases."),
        ("Cyber recovery vault design", "Approved the cyber recovery vault design."),
    ],
    "IE": [
        ("Q{q} technology and resilience report for the Board Risk Committee", "Approved the Q{q} technology and operational resilience report for the Board Risk Committee."),
        ("Core banking migration re-plan", "Approved the core banking migration re-plan with a revised go-live in Q3 2027, for Board noting."),
        ("Important business service self-assessment", "Endorsed the important business service self-assessment for Board approval."),
        ("Extension request: exit plan testing audit issue", "Approved a 3-month extension for the exit plan testing audit issue, subject to Internal Audit agreement."),
        ("Exit strategy for the card processing provider", "Approved the exit strategy for the card processing provider."),
        ("Mobile banking release approach", "Approved a phased release of the re-platformed mobile banking app."),
        ("Data centre exit sequencing", "Approved the revised sequencing of the Dublin data centre exit."),
        ("Security operations centre operating model", "Approved the 24x7 security monitoring operating model."),
        ("Risk acceptance: legacy fund accounting password settings", "Approved a risk acceptance until the fund accounting platform is replaced, with monitoring controls."),
        ("Regulatory reporting lineage scope", "Approved the scope of the regulatory reporting data lineage project."),
        ("DORA incident classification procedure", "Approved the updated incident classification procedure aligned with the DORA criteria."),
    ],
}

COMMITTEE_AGENDA = {
    "SE-ORC": [("Scenario testing results", "For Discussion", "Resilience", "Annika Vogt"),
               ("Impact tolerances review", "For Decision", "Resilience", "Annika Vogt"),
               ("Major ICT incidents and DORA reporting", "For Noting", "Resilience", "Annika Vogt"),
               ("ICT third-party concentration risk", "For Noting", "ThirdParty", "Annika Vogt")],
    "SE-MB": [("Quarterly technology update", "For Noting", "KPIs", "Katharina Lenz"),
              ("Technology strategy progress", "For Discussion", "Strategy", "Katharina Lenz"),
              ("Escalations from the Technology Forum", "For Decision", "Escalations", "Katharina Lenz"),
              ("Operational resilience and DORA compliance", "For Noting", "Resilience", "Matteo Ferraro")],
    "IE-BRC": [("Technology and operational resilience risk report", "For Noting", "KPIs", "Declan O'Connor"),
               ("Major ICT incidents and DORA reporting", "For Noting", "Resilience", "Patrick Lynch"),
               ("Impact tolerance breaches", "For Discussion", "Resilience", "Patrick Lynch"),
               ("Escalations from the Ireland Technology Forum", "For Decision", "Escalations", "Declan O'Connor")],
    "IE-BAC": [("Technology audit issues status", "For Noting", "Audit", "Mairead Walsh"),
               ("External audit IT findings", "For Noting", "Audit", "Jonathan Pierce"),
               ("Internal Audit technology plan", "For Decision", "AuditPlan", "Mairead Walsh")],
    "IE-BOARD": [("Quarterly technology update", "For Noting", "KPIs", "Declan O'Connor"),
                 ("Technology strategy progress", "For Discussion", "Strategy", "Declan O'Connor"),
                 ("Operational resilience self-assessment", "For Decision", "Resilience", "Emma Kavanagh")],
}

ACTION_TEMPLATES = {
    "KPIs": ["Present a plan to return {kpi} to Green", "Validate the {kpi} data source with the system owner",
             "Add root-cause commentary for Amber and Red KPIs to the next pack"],
    "Portfolio": ["Present a recovery plan for {project}", "Reconcile the {project} forecast with Finance",
                  "Confirm benefits tracking for {project} with Product"],
    "Resilience": ["Complete the root cause analysis for {incident}", "Update the scenario test plan for {function}",
                   "Confirm third-party recovery commitments for {function}"],
    "Cyber": ["Close critical vulnerabilities past SLA on internet-facing systems", "Report patch compliance by business unit",
              "Brief the forum on phishing simulation results"],
    "Audit": ["Agree a revised remediation plan for {issue} with Internal Audit", "Provide closure evidence for {issue}"],
    "ThirdParty": ["Schedule the exit plan test for {provider}", "Update the register of information for new arrangements"],
    "Strategy": ["Refresh the target for '{objective}' in the strategy scorecard", "Prepare the annual strategy refresh paper"],
    "Escalations": ["Present a revised delivery plan for the escalated actions", "Confirm resourcing for overdue remediation"],
    "AuditPlan": ["Circulate the approved Internal Audit technology plan to management"],
    "Decision": ["Circulate the approved paper to the {parent}", "Record the decision in the risk acceptance register"],
}
EXT_REASONS = ["Vendor dependency", "Resource conflict with year-end change freeze", "Scope clarified by the forum",
               "Awaiting Finance approval", "Dependent on the Internal Audit review"]
EVIDENCE = ["Paper presented at the following meeting; minutes reference the decision", "Updated scorecard published in the pack",
            "Reconciliation signed off by the Finance partner", "Root cause analysis report filed in the incident record",
            "Exit plan test report uploaded to the register of information", "Remediation plan approved and filed",
            "Owner confirmation and supporting screenshots filed", "Internal Audit acknowledgement received"]


def _slug(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if c.isalnum())


def _email(name: str, domain: str) -> str:
    parts = name.split()
    return f"{_slug(parts[0])}.{_slug(parts[-1])}@{domain}"


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def nth_weekday(y: int, m: int, wd: int, n: int) -> date:
    d = date(y, m, 1)
    while d.weekday() != wd:
        d += timedelta(days=1)
    return d + timedelta(weeks=n - 1)


def last_weekday(y: int, m: int, wd: int) -> date:
    d = T.period_end(f"{y}-{m:02d}")
    while d.weekday() != wd:
        d -= timedelta(days=1)
    return d


SCHEDULE = {
    "SE-TF": lambda: [nth_weekday(YEAR, m, 3, 3) for m in range(1, 13)],
    "IE-TF": lambda: [nth_weekday(YEAR, m, 1, 4) for m in range(1, 13)],
    "SE-ORC": lambda: [last_weekday(YEAR, m, 2) for m in (2, 5, 8, 11)],
    "IE-BAC": lambda: [nth_weekday(YEAR, m, 2, 3) for m in (2, 5, 8, 11)],
    "SE-MB": lambda: [last_weekday(YEAR, m, 0) for m in (3, 6, 9)] + [nth_weekday(YEAR, 12, 0, 2)],
    "IE-BRC": lambda: [nth_weekday(YEAR, m, 3, 2) for m in (3, 6, 9, 12)],
    "IE-BOARD": lambda: [last_weekday(YEAR, m, 3) for m in (3, 6, 9)] + [nth_weekday(YEAR, 12, 3, 3)],
}


def smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class _Gen:
    def __init__(self, db: Session, rng: random.Random, today: date):
        self.db, self.rng, self.today = db, rng, today
        self.people: dict[str, Stakeholder] = {}
        self.entities: dict[str, LegalEntity] = {}
        self.forums: dict[str, GovernanceForum] = {}
        self.kpis: dict[str, KpiDefinition] = {}
        self.objectives: dict[str, StrategicObjective] = {}
        self.strategies: dict[str, TechStrategy] = {}
        self.projects: dict[str, TechProject] = {}
        self.functions: dict[str, CriticalFunction] = {}
        self.providers: dict[str, IctThirdParty] = {}
        self.meetings: list[ForumMeeting] = []
        self.incidents: list[IctIncident] = []
        self.tests: list[ResilienceTest] = []
        self.issues: list[AuditIssue] = []
        self.action_n = 0

    def pid(self, name: str | None) -> int | None:
        return self.people[name].id if name else None

    # ------------------------------------------------------------------ reference
    def reference(self) -> None:
        db = self.db
        jur = {j.code: j for j in db.execute(select(Jurisdiction).order_by(Jurisdiction.id)).scalars()}
        for name, title, fn, jcode in R.PEOPLE:
            domain = "audit-firm.example" if fn == "External Audit" else "emeaguard-bank.example"
            s = Stakeholder(name=name, title=title, function=fn, email=_email(name, domain), jurisdiction_id=jur[jcode].id if jcode else None)
            db.add(s)
            self.people[name] = s
        db.flush()

        for code, name, short, etype, jcode, _parent, group, regs, regulated, dora_scope, desc, head in R.ENTITIES:
            e = LegalEntity(code=code, name=name, short_name=short, entity_type=etype, jurisdiction_id=jur[jcode].id, governance_group=group,
                            regulators=regs, regulated=regulated, dora_in_scope=dora_scope, description=desc, head_of_technology_id=self.pid(head))
            db.add(e)
            self.entities[code] = e
        db.flush()
        for code, *rest in R.ENTITIES:
            parent = rest[4]
            if parent:
                self.entities[code].parent_id = self.entities[parent].id

        for code, name, ftype, group, entity, chair, sec, freq, quorum, _parent, tor, purpose, members in R.FORUMS:
            f = GovernanceForum(code=code, name=name, forum_type=ftype, governance_group=group, legal_entity_id=self.entities[entity].id,
                                chair_id=self.pid(chair), secretary_id=self.pid(sec), frequency=freq, quorum=quorum, purpose=purpose,
                                tor_last_reviewed=_d(tor))
            f.members = [ForumMember(stakeholder_id=self.pid(n), role=role, voting=voting) for n, role, voting in members]
            db.add(f)
            self.forums[code] = f
        db.flush()
        for code, *rest in R.FORUMS:
            parent = rest[8]
            if parent:
                self.forums[code].parent_forum_id = self.forums[parent].id

        for code, name, cat, unit, direction, green, amber, source, derivation, owner, desc in R.KPIS:
            k = KpiDefinition(code=code, name=name, category=cat, unit=unit, direction=direction, green=green, amber=amber, source=source,
                              derived=derivation is not None, derivation=derivation, owner_id=self.pid(owner), description=desc)
            db.add(k)
            self.kpis[code] = k
        for code, name, area, sev, desc, follow in R.RECORD_CHECKS:
            db.add(RecordCheck(code=code, name=name, area=area, severity=sev, description=desc, follow_up=follow))

        for code, name, group, entity, horizon, version, approver, approved, reviewed, owner, summary, objectives in R.STRATEGIES:
            s = TechStrategy(code=code, name=name, governance_group=group, legal_entity_id=self.entities[entity].id, horizon=horizon,
                             version=version, approved_by_forum_id=self.forums[approver].id, approved_at=_d(approved),
                             last_reviewed=_d(reviewed), owner_id=self.pid(owner), summary=summary)
            s.objectives = [StrategicObjective(code=oc, pillar=pillar, title=title, metric=metric, unit=unit, direction=direction,
                                               baseline=base, current=cur, target=tgt, target_date=_d(tdate), owner_id=self.pid(oowner),
                                               status=status, last_updated=self.today - timedelta(days=self.rng.randint(8, 40)))
                            for oc, pillar, title, metric, unit, direction, base, cur, tgt, tdate, oowner, status in objectives]
            db.add(s)
            self.strategies[code] = s
        db.flush()
        for s in self.strategies.values():
            for o in s.objectives:
                self.objectives[o.code] = o

        for code, name, group, entity, tol, owner, services, review, desc in R.FUNCTIONS:
            f = CriticalFunction(code=code, name=name, governance_group=group, legal_entity_id=self.entities[entity].id, description=desc,
                                 impact_tolerance_hours=tol, owner_id=self.pid(owner), supporting_services=services, last_mapping_review=_d(review))
            db.add(f)
            self.functions[code] = f
        for (code, name, service, ptype, group, critical, fns, ref, end, locs, subst, plan, _tested, assessed, rating, intra) in R.PROVIDERS:
            tests = R.EXIT_TESTS.get(code, [])
            p = IctThirdParty(code=code, name=name, service=service, provider_type=ptype, governance_group=group, supports_critical=critical,
                              functions=fns, contract_ref=ref, contract_end=_d(end), data_locations=locs, substitutability=subst,
                              exit_plan=plan, exit_plan_since=_d(R.EXIT_PLAN_SINCE.get(code)), exit_tests=tests,
                              exit_plan_tested_at=_d(tests[-1]) if tests else None, last_assessment=_d(assessed), risk_rating=rating,
                              intra_group=intra)
            db.add(p)
            self.providers[code] = p
        for (code, name, group, entity, _obj, sponsor, lead, product, finance, driver, budget, start, end, _profile, desc) in R.PROJECTS:
            p = TechProject(code=code, name=name, description=desc, governance_group=group, legal_entity_id=self.entities[entity].id,
                            objective_id=None, business_sponsor_id=self.pid(sponsor), tech_lead_id=self.pid(lead),
                            product_owner_id=self.pid(product), finance_partner_id=self.pid(finance), phase="Initiation",
                            regulatory_driver=driver, budget_k=budget, start_date=_d(start), planned_end=_d(end),
                            benefits="Tracked by the business sponsor; see the business case.")
            db.add(p)
            self.projects[code] = p
        db.flush()
        for (code, _n, _g, _e, obj, *_rest) in R.PROJECTS:
            if obj:
                self.projects[code].objective_id = self.objectives[obj].id

    # ------------------------------------------------------------------ meetings
    def meetings_calendar(self) -> None:
        rng, today = self.rng, self.today
        low_attendance = {("SE-TF", "Pierre Lambert"): 0.5, ("IE-TF", "Deirdre Ryan"): 0.62}
        for code, *_ in R.FORUMS:
            f = self.forums[code]
            g = f.governance_group
            for d in SCHEDULE[code]():
                q = (d.month - 1) // 3
                m = ForumMeeting(forum_id=f.id, meeting_ref=f"{code}-{d.year}-{d.month:02d}", title=f"{f.name}, {d:%B %Y}", meeting_date=d,
                                 location=("Frankfurt" if g == "SE" else "Dublin") + " and video conference", status="Scheduled",
                                 pack_due_date=T.add_business_days(d, -f.pack_lead_days), minutes_due_date=T.add_business_days(d, f.minutes_days))
                if m.pack_due_date <= today:
                    late = rng.random() < (0.30, 0.15, 0.06, 0.06)[q]
                    issued = T.add_business_days(m.pack_due_date, rng.randint(1, 3) if late else -rng.randint(0, 2))
                    if issued <= today:
                        m.pack_issued_at = issued
                        m.pack_version = "v1.1" if rng.random() < 0.1 else "v1.0"
                        m.status = "Pack Issued"
                if d <= today:
                    m.status = "Held"
                    self._attendance(m, f, low_attendance)
                    late = rng.random() < (0.25, 0.12, 0.05, 0.05)[q]
                    circ = T.add_business_days(m.minutes_due_date, rng.randint(1, 4)) if late else T.add_business_days(d, rng.randint(2, f.minutes_days))
                    if circ <= today:
                        m.minutes_circulated_at = circ
                self.db.add(m)
                self.meetings.append(m)
        self.db.flush()
        # Minutes are approved at the next meeting of the same forum (two deliberate exceptions).
        deferred = {"SE-TF-2026-04": 2, "IE-TF-2026-02": 2}
        by_forum: dict[int, list[ForumMeeting]] = {}
        for m in sorted(self.meetings, key=lambda m: m.meeting_date):
            by_forum.setdefault(m.forum_id, []).append(m)
        for ms in by_forum.values():
            for i, m in enumerate(ms):
                j = i + deferred.get(m.meeting_ref, 1)
                if m.minutes_circulated_at and j < len(ms) and ms[j].meeting_date <= today:
                    m.minutes_approved_at = ms[j].meeting_date
                    m.status = "Minutes Approved"
        for m in self.meetings:
            self._agenda(m, self.forums_by_id()[m.forum_id])

    def forums_by_id(self) -> dict[int, GovernanceForum]:
        return {f.id: f for f in self.forums.values()}

    def _attendance(self, m: ForumMeeting, f: GovernanceForum, low: dict) -> None:
        rng = self.rng
        names = {p.id: n for n, p in self.people.items()}
        inquorate = m.meeting_ref == "IE-TF-2026-08"  # summer meeting: deliberately not quorate
        rows = []
        present_voting = 0
        for mem in f.members:
            name = names[mem.stakeholder_id]
            if mem.role == "Secretary":
                status = "Present"
            elif inquorate and mem.voting:
                status = "Present" if mem.role == "Chair" or present_voting < 3 and name in ("Orla Quinn", "Ronan Hughes") else "Apologies"
            else:
                p = 0.97 if mem.role == "Chair" else low.get((f.code, name), 0.95 if f.forum_type == "Board" else 0.92)
                r = rng.random()
                status = "Present" if r < p else "Delegate" if r < p + 0.03 and mem.voting and mem.role != "Chair" else "Apologies" if r < 0.985 else "Absent"
            if mem.voting and status in ("Present", "Delegate"):
                present_voting += 1
            rows.append([mem, status])
        if not inquorate:  # make sure chance alone never leaves a meeting inquorate
            for row in rows:
                if present_voting >= f.quorum:
                    break
                if row[0].voting and row[1] in ("Apologies", "Absent") and (f.code, names[row[0].stakeholder_id]) not in low:
                    row[1] = "Present"
                    present_voting += 1
        m.attendance = [MeetingAttendance(stakeholder_id=mem.stakeholder_id, status=s) for mem, s in rows]
        m.quorum_met = present_voting >= f.quorum

    def _agenda(self, m: ForumMeeting, f: GovernanceForum) -> None:
        g, month = f.governance_group, m.meeting_date.month
        chair = self.people_by_id(f.chair_id)
        sec = self.people_by_id(f.secretary_id)
        items: list[tuple[str, str, str, str | None, int]] = []
        if f.forum_type == "Technology Forum":
            P = PRESENTERS[g]
            items = [("Welcome, apologies and declarations of interest", "Standing", "Welcome", chair, 5),
                     ("Minutes of the previous meeting and action log", "Standing", "Minutes", P["Minutes"], 10),
                     ("Technology KPI scorecard", "Standing", "KPIs", P["KPIs"], 15),
                     ("Strategic project portfolio and Finance update", "Standing", "Portfolio", P["Portfolio"], 20),
                     ("Operational resilience and ICT incidents", "Standing", "Resilience", P["Resilience"], 15),
                     ("Cyber security and vulnerability management", "For Noting", "Cyber", P["Cyber"], 10),
                     ("Audit, regulatory and self-identified issues", "Standing", "Audit", P["Audit"], 10)]
            if month in (3, 6, 9, 12):
                items += [("ICT third-party risk and register of information", "For Noting", "ThirdParty", P["ThirdParty"], 10),
                          ("Technology strategy progress", "For Discussion", "Strategy", P["Strategy"], 15)]
            pool = DECISIONS[g]
            if month in (3, 6, 9, 12):
                items.append((pool[0][0].format(q=(month - 1) // 3 + 1), "For Decision", "Decision", chair, 10))
            items.append((pool[1 + (month - 1) % (len(pool) - 1)][0], "For Decision", "Decision", P["Strategy"] if g == "SE" else chair, 15))
            if f.code == "SE-TF" and month == 12:
                items += [("Annual technology strategy refresh", "For Decision", "Strategy", P["Strategy"], 20),
                          ("Terms of reference annual review", "For Decision", "Governance", sec, 10)]
            items.append(("Any other business", "Standing", "AOB", chair, 5))
        else:
            items = [("Minutes and matters arising (technology items)", "Standing", "Minutes", sec, 5)]
            items += [(t, typ, topic, who, 15) for t, typ, topic, who in COMMITTEE_AGENDA[f.code]]
        papers = {"KPIs", "Portfolio", "Resilience", "Audit", "Decision", "Strategy", "Escalations", "AuditPlan", "ThirdParty", "Governance"}
        m.agenda = [AgendaItem(seq=i + 1, title=t, item_type=typ, topic=topic, presenter_id=self.pid(who) if who else None,
                               paper_ref=f"{m.meeting_ref}/{i + 1:02d}" if topic in papers else None, duration_minutes=mins)
                    for i, (t, typ, topic, who, mins) in enumerate(items)]

    def people_by_id(self, pid: int | None) -> str | None:
        for n, p in self.people.items():
            if p.id == pid:
                return n
        return None

    # ------------------------------------------------------------------ projects and finance
    def portfolio(self) -> None:
        rng = self.rng
        mismatch = {("TP-SE-04", "2026-04"): 0.07, ("TP-SE-07", "2026-09"): 0.095, ("TP-IE-01", "2026-10"): -0.08, ("TP-IE-03", "2026-10"): 0.12}
        green_override = {("TP-SE-09", "2026-06"), ("TP-IE-06", "2026-10")}
        skip_reports = {("TP-IE-08", "2026-09"), ("TP-IE-08", "2026-10")}
        for (code, _n, _g, _e, _o, _s, _l, _p, _f, _drv, budget, start_s, end_s, profile, _desc) in R.PROJECTS:
            p = self.projects[code]
            start, end = _d(start_s), _d(end_s)
            months = T.periods_between(T.period_of(start), T.period_of(end))
            n_months = len(months)
            spend_to = min(LAST_REPORTED_PERIOD, months[-1])
            ledger = 0.0
            cumulative: dict[str, float] = {}
            for i, per in enumerate(T.periods_between(months[0], spend_to), start=1):
                k = int(per[5:]) if per.startswith(str(YEAR)) else 0
                factor = {"green": 1.0, "complete": 0.98, "amber": 1.05, "red": 1.15,
                          "recovering": 1.1 if k <= 5 else 0.95, "deteriorating": 1.0 if k <= 6 else 1.12}[profile]
                planned = budget * (smooth(i / n_months) - smooth((i - 1) / n_months))
                amount = round(planned * factor * (1 + rng.uniform(-0.06, 0.06)), 1)
                ledger += amount
                cumulative[per] = round(ledger, 1)
                self.db.add(FinanceActual(project_id=p.id, period=per, amount_k=amount, cost_centre=f"CC-{code[3:].replace('-', '')}",
                                          posted_at=T.add_business_days(T.period_end(per), 3)))
            last_pct = 0
            for per in T.periods_between(max(f"{YEAR}-01", months[0]), spend_to):
                if (code, per) in skip_reports:
                    continue
                k = int(per[5:])
                if profile in ("green", "complete"):
                    eac, slip = 1.0 + rng.uniform(-0.03, 0.03), 0
                elif profile == "amber":
                    eac, slip = rng.uniform(1.06, 1.085), rng.randint(10, 20)
                elif profile == "red":
                    eac, slip = 1.06 + 0.017 * k, 20 + 9 * k
                elif profile == "recovering":
                    eac = 1.12 if k <= 6 else 1.12 - 0.02 * (k - 6)
                    slip = 45 if k <= 6 else max(10, 45 - 9 * (k - 6))
                else:  # deteriorating
                    eac, slip = (1.01, 0) if k <= 6 else (1.07, 20) if k <= 8 else (1.13, 40)
                elapsed = T.periods_between(months[0], per)
                pct = 100 if profile == "complete" and per >= months[-1] else min(99, round(100 * smooth(len(elapsed) / (n_months + slip / 30))))
                pct = max(pct, last_pct)
                last_pct = pct
                rag_b = "Green" if eac <= 1.05 else "Amber" if eac <= 1.10 else "Red"
                rag_s = "Green" if slip <= 0 else "Amber" if slip <= 30 else "Red"
                rag_sc = "Amber" if profile == "red" and k >= 7 else "Green"
                overall = "Green" if (code, per) in green_override else T.worst_rag(rag_b, rag_s, rag_sc)
                actuals = round(cumulative[per] * (1 + mismatch.get((code, per), 0) + rng.uniform(-0.01, 0.01)), 1)
                summary = {"Green": "On track against plan.", "Amber": "Pressure on budget or schedule; mitigation in place.",
                           "Red": "Off track; recovery plan presented to the forum."}[overall]
                self.db.add(ProjectStatusReport(
                    project_id=p.id, period=per, report_date=T.add_business_days(T.period_end(per), rng.randint(3, 6)),
                    rag_overall=overall, rag_schedule=rag_s, rag_budget=rag_b, rag_scope=rag_sc, forecast_k=round(budget * eac, 1),
                    actuals_to_date_k=actuals, forecast_end=end + timedelta(days=slip), percent_complete=pct, summary=summary))
            p.phase = ("Closed" if last_pct >= 100 else "Deploy" if last_pct >= 90 else "Test" if last_pct >= 70
                       else "Build" if last_pct >= 25 else "Design" if last_pct >= 10 else "Initiation")
        self.db.flush()

    # ------------------------------------------------------------------ incidents and resilience
    def incidents_and_tests(self) -> None:
        rng, today = self.rng, self.today
        groups = {"SE": [c for c in self.functions if c.startswith("CF-SE")], "IE": [c for c in self.functions if c.startswith("CF-IE")]}
        entities = {"SE": ["EGB-SE", "EGB-SE", "EGB-SE", "EGB-SE-PAR", "EGB-SE-AMS", "EGB-SE-LUX"],
                    "IE": ["EGB-IRL", "EGB-IRL", "EGFS-IRL", "EGB-SE-DUB", "EGTS-IRL"]}
        majors = [
            dict(group="SE", entity="EGB-SE", fn="CF-SE-01", title="Payment processing outage after a failed database failover",
                 detected=datetime(2026, 2, 17, 9, 40), facts=dict(critical_service=True, clients_affected=48000, clients_pct=12.5,
                 counterparts_pct=8, transactions_pct=14, duration_hours=5.5, downtime_hours=3.5, member_states=3, economic_impact_eur=85000),
                 root="Change failure", classify_h=2.0, initial_h=2.5, inter_h=60, final_d=25),
            dict(group="IE", entity="EGFS-IRL", fn="CF-IE-03", title="Unauthorised access to a fund administration server (contained)",
                 detected=datetime(2026, 4, 14, 22, 15), facts=dict(critical_service=True, duration_hours=9, downtime_hours=1.0,
                 data_loss=True, malicious_access=True, economic_impact_eur=140000), root="Cyber (intrusion)", classify_h=3.5,
                 initial_h=3.0, inter_h=64, final_d=27),
            dict(group="IE", entity="EGB-IRL", fn="CF-IE-01", title="Online and mobile banking unavailable during a cloud region degradation",
                 detected=datetime(2026, 7, 8, 7, 5), facts=dict(critical_service=True, clients_affected=152000, clients_pct=38, reputational=True,
                 duration_hours=6.4, downtime_hours=3.2, economic_impact_eur=60000), root="Third-party outage", classify_h=1.5,
                 initial_h=5.5, inter_h=70, final_d=28),  # initial notification 1.5h late
            dict(group="SE", entity="EGB-SE", fn="CF-SE-07", title="Market data feed failure disrupted pricing and trading",
                 detected=datetime(2026, 10, 6, 6, 30), facts=dict(critical_service=True, clients_affected=900, clients_pct=2,
                 duration_hours=26, downtime_hours=4.5, member_states=2, economic_impact_eur=180000), root="Third-party outage",
                 classify_h=3.0, initial_h=2.0, inter_h=66, final_d=26),
        ]
        rows = []
        for mj in majors:
            facts = dora.IncidentFacts(**mj["facts"])
            c = dora.classify(facts)
            assert c.major, mj["title"]
            det = mj["detected"]
            classified = det + timedelta(hours=mj["classify_h"])
            initial_due = dora.initial_deadline(det, classified)
            initial_sent = classified + timedelta(hours=mj["initial_h"])
            inter_due = dora.intermediate_deadline(initial_sent)
            inter_sent = initial_sent + timedelta(hours=mj["inter_h"])
            final_due = dora.final_deadline(inter_sent)
            final_sent = inter_sent + timedelta(days=mj["final_d"])
            rows.append(dict(title=mj["title"], group=mj["group"], entity=mj["entity"], fn=mj["fn"], detected=det, classified=classified,
                             facts=facts, c=c, root=mj["root"], initial_due=initial_due, initial_sent=initial_sent, inter_due=inter_due,
                             inter_sent=inter_sent, final_due=final_due, final_sent=final_sent if final_sent.date() <= today else None))
        span_min = (date(YEAR, 11, 24) - date(YEAR, 1, 3)).days * 1440
        crit_keys = ["clients", "duration", "geographic", "economic", "reputational", "data_loss"]
        for _ in range(44):
            g = "SE" if rng.random() < 0.58 else "IE"
            fn = rng.choice(groups[g]) if rng.random() < 0.55 else None
            critical = fn is not None and rng.random() < 0.55
            det = datetime(YEAR, 1, 3) + timedelta(minutes=rng.randint(0, span_min))
            dur = round(rng.uniform(0.3, 8), 1)
            f = dict(critical_service=critical, clients_affected=int(rng.uniform(0, 30000)), clients_pct=round(rng.uniform(0, 6), 1),
                     counterparts_pct=round(rng.uniform(0, 10), 1), transactions_pct=round(rng.uniform(0, 6), 1), duration_hours=dur,
                     downtime_hours=round(min(dur, rng.uniform(0, 1.8)), 1), member_states=1, economic_impact_eur=round(rng.uniform(2000, 60000), -2))
            picks = rng.sample(crit_keys, 2 if not critical and rng.random() < 0.25 else 1) if rng.random() < 0.45 else []
            for key in picks:
                if key == "clients":
                    f["clients_pct"] = round(rng.uniform(11, 25), 1)
                elif key == "duration":
                    f["duration_hours"] = round(rng.uniform(25, 40), 1)
                elif key == "geographic":
                    f["member_states"] = rng.randint(2, 4)
                elif key == "economic":
                    f["economic_impact_eur"] = round(rng.uniform(110000, 300000), -3)
                elif key == "reputational":
                    f["reputational"] = True
                else:
                    f["data_loss"] = True
            facts = dora.IncidentFacts(**f)
            c = dora.classify(facts)
            assert not c.major
            rows.append(dict(title=rng.choice(R.INCIDENT_TITLES), group=g, entity=rng.choice(entities[g]), fn=fn, detected=det,
                             classified=det + timedelta(hours=round(rng.uniform(0.5, 6), 1)), facts=facts, c=c, root=rng.choice(R.ROOT_CAUSES)))
        rows.sort(key=lambda r: r["detected"])
        for n, r in enumerate(rows, start=1):
            f = r["facts"]
            inc = IctIncident(
                incident_ref=f"INC-{YEAR}-{n:03d}", title=r["title"], governance_group=r["group"], legal_entity_id=self.entities[r["entity"]].id,
                function_id=self.functions[r["fn"]].id if r["fn"] else None, detected_at=r["detected"], classified_at=r["classified"],
                resolved_at=r["detected"] + timedelta(hours=f.duration_hours), critical_service=f.critical_service,
                clients_affected=f.clients_affected, clients_pct=f.clients_pct, counterparts_pct=f.counterparts_pct,
                transactions_pct=f.transactions_pct, reputational=f.reputational, duration_hours=f.duration_hours, downtime_hours=f.downtime_hours,
                member_states=f.member_states, data_loss=f.data_loss, malicious_access=f.malicious_access, economic_impact_eur=f.economic_impact_eur,
                classification="Major" if r["c"].major else "Not major", criteria_met=r["c"].criteria_met, root_cause=r["root"], status="Resolved",
                initial_due=r.get("initial_due"), initial_sent=r.get("initial_sent"), intermediate_due=r.get("inter_due"),
                intermediate_sent=r.get("inter_sent"), final_due=r.get("final_due"), final_sent=r.get("final_sent"))
            self.db.add(inc)
            self.incidents.append(inc)

        breaches = {("CF-SE-01", 0): (date(YEAR, 3, 11), 5.5), ("CF-IE-01", 0): (date(YEAR, 6, 3), 7.5), ("CF-SE-07", 1): (date(YEAR, 9, 16), 4.2)}
        types = list(R.SCENARIOS)
        tests = []
        for i, (code, fn) in enumerate(sorted(self.functions.items())):
            for half in (0, 1):
                if (code, half) in breaches:
                    when, rec = breaches[(code, half)]
                else:
                    lo, hi = (date(YEAR, 2, 2), date(YEAR, 5, 29)) if half == 0 else (date(YEAR, 8, 3), date(YEAR, 11, 20))
                    when = lo + timedelta(days=rng.randint(0, (hi - lo).days))
                    while when.weekday() >= 5:
                        when += timedelta(days=1)
                    rec = round(fn.impact_tolerance_hours * rng.uniform(0.35, 0.9), 1)
                ttype = types[(i + half) % len(types)]
                tests.append((when, code, ttype, rng.choice(R.SCENARIOS[ttype]), rec))
        tests.sort()
        for n, (when, code, ttype, scenario, rec) in enumerate(tests, start=1):
            fn = self.functions[code]
            ok = rec <= fn.impact_tolerance_hours
            t = ResilienceTest(test_ref=f"RT-{YEAR}-{n:03d}", function_id=fn.id, test_date=when, scenario=scenario, test_type=ttype,
                               recovery_hours=rec, within_tolerance=ok,
                               findings="Recovered within tolerance." if ok else
                               f"Recovery took {rec:g}h against a {fn.impact_tolerance_hours:g}h tolerance; root causes documented.")
            self.db.add(t)
            self.tests.append(t)
        self.db.flush()
        # Remediation actions for two of the three breaches; the market data breach is left without one (RC-19 finds it).
        for t in self.tests:
            fn = next(f for f in self.functions.values() if f.id == t.function_id)
            if t.within_tolerance or fn.code == "CF-SE-07":
                continue
            raised = T.add_business_days(t.test_date, 3)
            if fn.code == "CF-SE-01":
                a = self._new_action("Resilience", "SE", "EGB-SE", "Automate the payments database failover to recover within the 4-hour tolerance",
                                     "Stefan Krüger", raised, raised + timedelta(days=45), "High", resilience_test_id=t.id)
                a.status, a.closed_at = "Closed", date(YEAR, 5, 28)
                a.closure_evidence = "Automated failover runbook implemented; retest recovered in 2.6h"
            else:
                a = self._new_action("Resilience", "IE", "EGB-IRL", "Remove the single point of failure in the mobile banking identity flow",
                                     "Orla Quinn", raised, date(YEAR, 8, 31), "High", resilience_test_id=t.id)
                self._extend(a, date(YEAR, 8, 24), date(YEAR, 9, 30), "Vendor dependency", "Aisling Murphy")
                a.status = "In Progress"
                a.escalated_to_forum_id, a.escalated_at = self.forums["IE-BRC"].id, date(YEAR, 11, 3)
                a.history = [*a.history, {"date": "2026-11-03", "change": "escalated", "to": "IE-BRC", "by": "Aisling Murphy",
                                          "reason": "More than 30 days overdue"}]

    # ------------------------------------------------------------------ actions
    def _new_action(self, source: str, group: str, entity: str | None, title: str, owner: str | None, raised: date, due: date | None,
                    priority: str, **links) -> GovernanceAction:
        self.action_n += 1
        a = GovernanceAction(action_ref=f"GA-{raised.year}-{self.action_n:04d}", source=source, governance_group=group,
                             legal_entity_id=self.entities[entity].id if entity else None, title=title[:220], description="",
                             owner_id=self.pid(owner), priority=priority, raised_at=raised, original_due_date=due, due_date=due, status="Open", extension_count=0,
                             history=[{"date": raised.isoformat(), "change": "created", "by": owner or "secretariat", "reason": f"Raised ({source})"}],
                             **links)
        self.db.add(a)
        return a

    def _extend(self, a: GovernanceAction, when: date, new_due: date, reason: str, by: str) -> None:
        a.history = [*a.history, {"date": when.isoformat(), "change": "due_date", "from": a.due_date.isoformat(), "to": new_due.isoformat(),
                                  "by": by, "reason": reason}]
        a.due_date = new_due
        a.extension_count += 1

    def _lifecycle(self, a: GovernanceAction, esc_code: str, p_no_evidence: float, secretary: str) -> None:
        """Extensions, closure and escalation for an action, all dated so the record checks can look back."""
        rng, today = self.rng, self.today
        r = rng.random()
        n_ext = 3 if r < 0.025 else 2 if r < 0.07 else 1 if r < 0.22 else 0
        for _ in range(n_ext):
            when = max(a.raised_at + timedelta(days=1), a.due_date - timedelta(days=rng.randint(1, 6)))
            if when > today:
                break
            self._extend(a, when, a.due_date + timedelta(days=rng.randint(14, 30)), rng.choice(EXT_REASONS), secretary)
        closed = max(a.raised_at + timedelta(days=3), a.due_date + timedelta(days=int(rng.gauss(-4, 14))))
        if closed <= today:
            a.status, a.closed_at = "Closed", closed
            a.closure_evidence = None if rng.random() < p_no_evidence else rng.choice(EVIDENCE)
            a.history = [*a.history, {"date": closed.isoformat(), "change": "status", "from": "Open", "to": "Closed", "by": secretary,
                                      "reason": "Completed"}]
        else:
            a.status = rng.choice(["Open", "In Progress", "In Progress"])
        trigger = a.due_date + timedelta(days=T.ESCALATION_DAYS + 1)
        if trigger <= today and (a.closed_at is None or a.closed_at > trigger) and rng.random() < 0.72:
            esc = trigger + timedelta(days=rng.randint(0, 9))
            if esc <= today and (a.closed_at is None or esc < a.closed_at):
                a.escalated_to_forum_id, a.escalated_at = self.forums[esc_code].id, esc
                a.history = [*a.history, {"date": esc.isoformat(), "change": "escalated", "to": esc_code, "by": secretary,
                                          "reason": "More than 30 days overdue"}]

    def audit_issues(self) -> None:
        rng, today = self.rng, self.today
        windows = {"Critical": 75, "High": 150, "Medium": 200, "Low": 240}
        start, span = date(2025, 7, 15), (date(YEAR, 10, 30) - date(2025, 7, 15)).days
        unvalidated = {5, 13}  # closed by management without Internal Audit validation (RC-17)
        unapproved = {9, 16, 18}  # past due without an approved extension (RC-16); 18 has a proposed date
        for i, (title, source, rating, group, entity, owner) in enumerate(R.AUDIT_ISSUES):
            raised = start + timedelta(days=round(i * span / (len(R.AUDIT_ISSUES) - 1)) + rng.randint(-6, 6))
            raised = min(raised, today - timedelta(days=20))
            due = raised + timedelta(days=windows[rating] + rng.randint(-20, 20))
            iss = AuditIssue(issue_ref=f"AUD-{raised.year}-{i + 1:03d}", title=title, description=f"{source} finding: {title.lower()}.",
                             source=source, rating=rating, governance_group=group, legal_entity_id=self.entities[entity].id, raised_date=raised,
                             original_due=due, owner_id=self.pid(owner), status="Open")
            complete = None  # management completion date
            if i in unapproved and due < today:
                iss.status = "In Progress"
                if i == 18:
                    iss.revised_due = due + timedelta(days=90)  # proposed, never approved
            elif due < today:
                if rng.random() < 0.3:
                    iss.revised_due, iss.extension_approved = due + timedelta(days=rng.randint(60, 120)), True
                eff = iss.revised_due or due
                complete = min(eff - timedelta(days=rng.randint(5, 40)), today - timedelta(days=2))
                complete = max(complete, raised + timedelta(days=40))
            elif rng.random() < 0.25 and raised < today - timedelta(days=90):
                complete = today - timedelta(days=rng.randint(3, 30))
            if complete:
                validated = complete + timedelta(days=rng.randint(7, 25))
                if i in unvalidated:
                    iss.status, iss.closed_at = "Closed", complete
                elif validated <= today:
                    iss.status, iss.closed_at, iss.validated_by_audit, iss.validated_at = "Closed", validated, True, validated
                else:
                    iss.status = "Pending Validation"
            elif iss.status == "Open" and raised < today - timedelta(days=30):
                iss.status = "In Progress"
            self.db.add(iss)
            self.issues.append(iss)
        self.db.flush()
        for iss in self.issues:
            k = 3 if iss.rating == "Critical" else 1 if iss.rating == "Low" else rng.randint(1, 2)
            owner = self.people_by_id(iss.owner_id)
            eff_due = iss.revised_due if iss.extension_approved else iss.original_due
            sec = "Lea Wagner" if iss.governance_group == "SE" else "Aisling Murphy"
            esc = "SE-MB" if iss.governance_group == "SE" else "IE-BAC"
            templates = ["Design the remediation for: {t}", "Implement the control change for: {t}", "Provide evidence to Internal Audit for: {t}"]
            for j in range(k):
                raised = iss.raised_date + timedelta(days=rng.randint(7, 21))
                due = raised + timedelta(days=max(30, round((eff_due - raised).days * (j + 1) / k)))
                a = self._new_action("Audit", iss.governance_group, self.entity_code(iss.legal_entity_id),
                                     templates[min(j, 2)].format(t=iss.title.lower()), owner, raised, due,
                                     T.priority_from_rating(iss.rating), audit_issue_id=iss.id)
                if iss.status in ("Closed", "Pending Validation"):
                    done = iss.closed_at or (iss.validated_at or today)
                    if iss.status == "Pending Validation":
                        done = today - timedelta(days=rng.randint(10, 40))
                    closed = max(raised + timedelta(days=5), min(done, due + timedelta(days=rng.randint(-10, 10))))
                    a.status, a.closed_at, a.closure_evidence = "Closed", closed, rng.choice(EVIDENCE)
                    a.history = [*a.history, {"date": closed.isoformat(), "change": "status", "from": "Open", "to": "Closed", "by": sec,
                                              "reason": "Completed"}]
                else:
                    self._lifecycle(a, esc, 0.03, sec)

    def entity_code(self, entity_id: int) -> str:
        return next(c for c, e in self.entities.items() if e.id == entity_id)

    def forum_actions(self) -> None:
        rng, today = self.rng, self.today
        fid = self.forums_by_id()
        for m in sorted(self.meetings, key=lambda m: (m.meeting_date, m.id)):
            if m.meeting_date > today:
                continue
            f = fid[m.forum_id]
            g = f.governance_group
            q = (m.meeting_date.month - 1) // 3
            sec = self.people_by_id(f.secretary_id)
            parent = f.parent_forum_id and fid[f.parent_forum_id]
            esc_code = parent.code if parent else f.code
            topics = [i for i in m.agenda if i.topic in ACTION_TEMPLATES]
            n = rng.randint(3, 5) if f.forum_type == "Technology Forum" else rng.randint(1, 3)
            for _ in range(n):
                item = rng.choice(topics)
                tmpl = rng.choice(ACTION_TEMPLATES[item.topic])
                title = tmpl.format(kpi=rng.choice(list(self.kpis.values())).name, project=self._pick_project(g).name,
                                    incident=self._latest_incident(g, m.meeting_date), function=rng.choice(
                                        [x for x in self.functions.values() if x.governance_group == g]).name,
                                    issue=self._pick_issue(g, m.meeting_date), provider=rng.choice(
                                        [x for x in self.providers.values() if x.governance_group == g and x.supports_critical]).name,
                                    objective=rng.choice([o for o in self.objectives.values() if o.code.startswith(f"SO-{g}")]).title,
                                    parent=parent.name if parent else f.name)
                owner = self.people_by_id(item.presenter_id) or sec
                if rng.random() < 0.025:
                    owner = None  # recorded without an owner (RC-07)
                due = T.add_business_days(m.meeting_date, rng.choice([10, 15, 20, 30, 40]))
                a = self._new_action("Forum", g, self.entity_code(f.legal_entity_id), title, owner, m.meeting_date, due,
                                     rng.choices(["High", "Medium", "Low"], weights=[25, 55, 20])[0], meeting_id=m.id)
                self._lifecycle(a, esc_code, (0.08, 0.05, 0.03, 0.02)[q], sec)

    def _pick_project(self, g: str) -> TechProject:
        return self.rng.choice([p for p in self.projects.values() if p.governance_group == g])

    def _latest_incident(self, g: str, d: date) -> str:
        prior = [i for i in self.incidents if i.governance_group == g and i.detected_at.date() < d]
        return prior[-1].incident_ref if prior else "the latest priority 1 incident"

    def _pick_issue(self, g: str, d: date) -> str:
        opts = [i for i in self.issues if i.governance_group == g and i.raised_date <= d and (i.closed_at is None or i.closed_at > d)]
        return self.rng.choice(opts).issue_ref if opts else "the open audit issues"

    # ------------------------------------------------------------------ KPIs
    def kpi_values(self) -> None:
        rng = self.rng
        snap = T.load_snapshot(self.db)
        missing = {("TK-07", "IE", "2026-08")}
        very_late = {("TK-03", "SE", "2026-03"): 25, ("TK-16", "IE", "2026-05"): 18}
        mismatch = {("TK-09", "SE", "2026-03"): -1, ("TK-10", "IE", "2026-06"): 2, ("TK-08", "SE", "2026-08"): 10, ("TK-14", "IE", "2026-10"): -2.2}
        compiler = {"SE": "Lea Wagner", "IE": "Aisling Murphy"}
        for per in T.periods_between(f"{YEAR}-01", LAST_REPORTED_PERIOD):
            k = int(per[5:])
            q = (k - 1) // 3
            for code, kpi in self.kpis.items():
                for g in ("SE", "IE"):
                    if (code, g, per) in missing:
                        continue
                    if kpi.derived:
                        value = T.derive_kpi(snap, kpi.derivation, g, per)
                        if value is None:
                            continue
                        if (code, g, per) in mismatch:
                            value = max(0.0, min(100.0, round(value + mismatch[(code, g, per)], 1)))
                        submitted = T.add_business_days(T.period_end(per), rng.randint(2, 4))
                        by = compiler[g]
                    else:
                        value = self._series(code, g, k)
                        late = (code, g, per) in very_late
                        bd = very_late.get((code, g, per)) or (rng.randint(6, 12) if rng.random() < (0.10, 0.06, 0.03, 0.03)[q] else rng.randint(1, 4))
                        submitted = T.add_business_days(T.period_end(per), bd)
                        by = self.people_by_id(kpi.owner_id) if g == "SE" or late else compiler[g]
                    rag = T.rag_for(kpi, value)
                    self.db.add(KpiValue(kpi_id=kpi.id, governance_group=g, period=per, value=value, rag=rag, submitted_at=submitted,
                                         submitted_by=by, comment="" if rag == "Green" else f"{rag}: owner to present actions at the forum."))
        self.db.flush()

    def _series(self, code: str, g: str, k: int) -> float:
        n = self.rng.gauss
        se = g == "SE"
        if code == "TK-01":
            dips = {("SE", 2): 99.71, ("IE", 7): 99.58, ("SE", 10): 99.80, ("IE", 4): 99.84}
            return round(dips.get((g, k), min(99.99, (99.93 if se else 99.91) + n(0, 0.025))), 2)
        if code == "TK-03":
            spikes = {("SE", 2): 6.9, ("IE", 7): 7.6, ("SE", 10): 5.6, ("IE", 4): 6.1}
            return round(spikes.get((g, k), max(1.5, (4.9 - 0.18 * k if se else 4.6 - 0.12 * k) + n(0, 0.3))), 1)
        if code == "TK-04":
            return round(min(99.6, (96.6 + 0.23 * k if se else 97.0 + 0.16 * k) + n(0, 0.25)), 1)
        if code == "TK-05":
            return round(max(1.0, (7.6 - 0.31 * k if se else 6.4 - 0.17 * k) + n(0, 0.3)), 1)
        if code == "TK-06":
            return float(([6, 5, 5, 4, 4, 3, 2, 2, 1, 2] if se else [4, 4, 3, 3, 2, 2, 3, 2, 1, 1])[k - 1])
        if code == "TK-07":
            return round(min(99.5, (88.5 + 0.8 * k if se else 90.5 + 0.55 * k) + n(0, 0.5)), 1)
        if code == "TK-13":
            return round((9.7 - 0.25 * k if se else 12.6 - 0.37 * k) + n(0, 0.1), 1)
        if code == "TK-16":
            return ([100, 100, 92.3, 92.9, 93.8, 94.4, 94.7, 95.2, 95.5, 95.7] if se else [100, 100, 100, 90.0, 91.7, 92.3, 92.9, 93.3, 93.8, 94.1])[k - 1]
        raise ValueError(code)

    # ------------------------------------------------------------------ minutes
    def minutes(self) -> None:
        snap = T.load_snapshot(self.db)
        fid = self.forums_by_id()
        names = {p.id: n for n, p in self.people.items()}
        prev_by_forum: dict[int, ForumMeeting] = {}
        for m in sorted(self.meetings, key=lambda m: (m.meeting_date, m.id)):
            f = fid[m.forum_id]
            prev = prev_by_forum.get(f.id)
            prev_by_forum[f.id] = m
            if m.meeting_date > self.today:
                continue
            g, d = f.governance_group, m.meeting_date
            entries: list[MinuteEntry] = []
            n_dec = 0
            for item in m.agenda:
                text, kind = self._minute_text(snap, m, f, prev, item, names), "Discussion"
                if item.item_type == "For Decision":
                    n_dec += 1
                    kind = "Decision"
                    text = self._decision_text(snap, m, f, item)
                elif item.item_type in ("For Noting", "Standing"):
                    kind = "Noting"
                entries.append(MinuteEntry(agenda_item_id=item.id, kind=kind, text=text,
                                           decision_ref=f"D-{m.meeting_ref}-{n_dec:02d}" if kind == "Decision" else None))
            if m.quorum_met is False:
                voting = sum(1 for a in m.attendance if a.status in ("Present", "Delegate") and
                             any(mem.stakeholder_id == a.stakeholder_id and mem.voting for mem in f.members))
                entries.insert(0, MinuteEntry(kind="Noting", text=f"The meeting was not quorate ({voting} of {f.quorum} voting members present). "
                                                                  "The Chair proceeded with the agenda."))
            m.minutes = entries
            _ = g, d
        self.db.flush()

    def _minute_text(self, snap, m, f, prev, item, names) -> str:
        d, g = m.meeting_date, f.governance_group
        topic = item.topic
        if topic == "Welcome":
            apologies = [names[a.stakeholder_id] for a in m.attendance if a.status in ("Apologies", "Absent")]
            return (f"The Chair welcomed members. Apologies: {', '.join(apologies) if apologies else 'none'}. "
                    f"{'The meeting was quorate.' if m.quorum_met else 'The meeting was not quorate.'} No conflicts of interest were declared.")
        if topic == "Minutes":
            if prev is None:
                lead = "There were no previous minutes for approval this year."
            elif prev.minutes_approved_at == d:
                lead = f"The minutes of {prev.meeting_ref} were approved."
            else:
                lead = f"Approval of the minutes of {prev.meeting_ref} was deferred to the next meeting pending corrections."
            acts = [a for a in snap.actions if a.governance_group == g and a.source != "Record Check"]
            open_ = [a for a in acts if T.is_open_as_of(a, d)]
            overdue = [a for a in open_ if T.days_overdue_as_of(a, d) > 0]
            esc = [a for a in open_ if T.escalated_as_of(a, d)]
            since = prev.meeting_date if prev else date(YEAR, 1, 1)
            closed = [a for a in acts if a.closed_at and since < a.closed_at <= d]
            return f"{lead} The action log shows {len(open_)} open actions ({len(overdue)} overdue, {len(esc)} escalated); {len(closed)} closed since the last meeting."
        if topic == "KPIs":
            per = T.prev_period(T.period_of(d))
            vals = [(k, snap.values.get((k.id, g, per))) for k in snap.kpis]
            vals = [(k, v) for k, v in vals if v and v.submitted_at <= d]
            if not vals:
                return f"No KPI values were available for {per}."
            count = {r: sum(1 for _, v in vals if v.rag == r) for r in ("Green", "Amber", "Red")}
            reds = [f"{k.code} {k.name} ({v.value:g}{'%' if k.unit == '%' else ''})" for k, v in vals if v.rag == "Red"]
            tail = f" Red: {'; '.join(reds)}." if reds else " No KPIs were Red."
            return f"The forum reviewed the scorecard for {per}: {count['Green']} Green, {count['Amber']} Amber, {count['Red']} Red.{tail}"
        if topic == "Portfolio":
            reps = [(p, T.latest_report(p, d)) for p in snap.projects if p.governance_group == g]
            reps = [(p, r) for p, r in reps if r]
            if not reps:
                return "No project status reports were available."
            budget = sum(p.budget_k for p, _ in reps)
            fc = sum(r.forecast_k for _, r in reps)
            reds = [f"{p.code} {p.name}" for p, r in reps if r.rag_overall == "Red"]
            rag = {x: sum(1 for _, r in reps if r.rag_overall == x) for x in ("Green", "Amber", "Red")}
            return (f"{len(reps)} projects reported: {rag['Green']} Green, {rag['Amber']} Amber, {rag['Red']} Red. Portfolio forecast EUR "
                    f"{fc / 1000:,.1f}m against approved budgets of EUR {budget / 1000:,.1f}m ({100 * (fc - budget) / budget:+.1f}%)."
                    + (f" Recovery plans requested for {', '.join(reds)}." if reds else "") + " The Finance partner confirmed the actuals reconciliation.")
        if topic == "Resilience":
            since = prev.meeting_date if prev else date(YEAR, 1, 1)
            incs = [i for i in snap.incidents if i.governance_group == g and since < i.detected_at.date() <= d]
            majors = [i for i in incs if i.classification == "Major"]
            tests = [t for t in snap.tests if snap.function_group.get(t.function_id) == g and since < t.test_date <= d]
            txt = f"{len(incs)} ICT-related incidents since the last meeting, {len(majors)} classified as major under the DORA criteria."
            for i in majors:
                on_time = i.initial_sent and i.initial_due and i.initial_sent <= i.initial_due
                txt += f" {i.incident_ref}: initial notification {'met the deadline' if on_time else 'was submitted late'}."
            if tests:
                breaches = [t for t in tests if not t.within_tolerance]
                txt += f" {len(tests)} scenario tests completed, {len(breaches)} outside impact tolerance."
            return txt
        if topic == "Cyber":
            per = T.prev_period(T.period_of(d))
            v6 = snap.values.get((self.kpis["TK-06"].id, g, per))
            v7 = snap.values.get((self.kpis["TK-07"].id, g, per))
            parts = []
            if v6:
                parts.append(f"{v6.value:g} critical vulnerabilities past SLA")
            if v7:
                parts.append(f"critical patch compliance {v7.value:g}%")
            return ("The forum noted " + " and ".join(parts) + f" for {per}.") if parts else "The cyber update was noted."
        if topic in ("Audit", "AuditPlan"):
            iss = [i for i in snap.issues if i.governance_group == g and i.raised_date <= d and not (i.closed_at and i.closed_at <= d)]
            hi = sum(1 for i in iss if i.rating in ("Critical", "High"))
            pd = sum(1 for i in iss if T._issue_due(i) < d)
            return f"{len(iss)} audit and regulatory issues open ({hi} Critical or High, {pd} past due)."
        if topic == "ThirdParty":
            crit = [p for p in snap.providers if p.governance_group == g and p.supports_critical]
            ok = sum(1 for p in crit if T.has_exit_plan_as_of(p, d) and T.exit_tested_as_of(p, d)
                     and (d - T.exit_tested_as_of(p, d)).days <= 365)
            return f"{len(crit)} ICT providers support critical or important functions; {ok} have an exit plan tested in the last 12 months."
        if topic == "Strategy":
            objs = [o for s in snap.strategies if s.governance_group == g for o in s.objectives]
            st = {x: sum(1 for o in objs if o.status == x) for x in ("On Track", "At Risk", "Off Track", "Achieved")}
            return (f"Strategy objectives: {st['On Track']} on track, {st['At Risk']} at risk, {st['Off Track']} off track. "
                    "Owners were asked to refresh targets before the annual review.")
        if topic == "Escalations":
            return "The forum reviewed escalated actions."
        if topic == "AOB":
            return "There was no other business."
        return "Discussed."

    def _decision_text(self, snap, m, f, item) -> str:
        d, g, month = m.meeting_date, f.governance_group, m.meeting_date.month
        if f.forum_type == "Technology Forum":
            for title, text in DECISIONS[g]:
                q = (month - 1) // 3 + 1
                if item.title == title.format(q=q):
                    return text.format(q=q)
            return f"Approved: {item.title}."
        if item.topic == "Escalations":
            esc = [a for a in snap.actions if a.governance_group == g and a.escalated_at and a.escalated_at <= d and T.is_open_as_of(a, d)]
            return (f"Noted {len(esc)} escalated actions and directed owners to present revised plans to the next Technology Forum."
                    if esc else "Noted that no actions were escalated this quarter.")
        if f.code == "SE-ORC":
            return ("Approved the impact tolerances for the SE's critical or important functions"
                    + (", including the 4-hour tolerance for payment processing." if month >= 5 else "."))
        if f.code == "IE-BAC":
            return {2: "Approved the 2026 Internal Audit technology plan.", 5: "Approved adding a DORA thematic review to the Internal Audit technology plan.",
                    8: "Noted progress against the Internal Audit technology plan.", 11: "Approved the draft 2027 Internal Audit technology plan."}.get(
                        month, "Noted the Internal Audit technology plan.")
        if f.code == "IE-BOARD":
            return ("Approved the operational resilience self-assessment and the impact tolerances." if month == 3
                    else "Noted progress on operational resilience remediation.")
        return f"Approved: {item.title}."

    # ------------------------------------------------------------------ record-check replay
    def replay_record_checks(self, audit: AuditTrail) -> None:
        run_dates = [T.period_end(p) for p in T.periods_between(f"{YEAR}-01", LAST_REPORTED_PERIOD)] + [self.today]
        for d in run_dates:
            self._fix_followups(d)
            final = d == self.today
            T.run_record_checks(self.db, audit if final else None, as_of=d, actor="record-checks",
                                now=datetime.combine(d, time(20, 30)) if final else None)
            self.db.flush()

    def _fix_followups(self, until: date) -> None:
        rng = self.rng
        open_fus = list(self.db.execute(select(GovernanceAction).where(GovernanceAction.source == "Record Check",
                                                                       GovernanceAction.status != "Closed").order_by(GovernanceAction.id)).scalars())
        for fu in open_fus:
            if fu.raised_at >= until - timedelta(days=5) or rng.random() > 0.8:
                continue
            span = (until - fu.raised_at).days - 1
            when = fu.raised_at + timedelta(days=rng.randint(3, max(3, min(span, 25))))
            evidence = self._fix(fu, when)
            if not evidence:
                continue
            fu.status, fu.closed_at, fu.closure_evidence = "Closed", when, evidence
            fu.history = [*fu.history, {"date": when.isoformat(), "change": "status", "from": "Open", "to": "Closed",
                                        "by": self.people_by_id(fu.owner_id) or "secretariat", "reason": "Follow-up completed"}]

    def _fix(self, fu: GovernanceAction, when: date) -> str | None:
        rng, db = self.rng, self.db
        code = fu.record_check_code
        rid = fu.dedup_key.split("|")[0]
        ident = rid.split(":", 1)[1]
        acks = {
            "RC-01": "Pack timetable re-confirmed with presenters; reminder now issued 8 business days before each meeting.",
            "RC-02": "Draft minutes circulated; minute-taking template streamlined to circulate within 2 business days.",
            "RC-04": "Decisions ratified at the next quorate meeting; ratification minuted.",
            "RC-05": "Chair discussed attendance with the member; a standing delegate has been nominated.",
            "RC-13": "Accrual timing difference agreed with the Finance partner; corrected in the next status report.",
            "RC-15": "PMO restated the project RAG status in the next status report.",
            "RC-18": "Lessons learned recorded: classification on-call rota added to the incident runbook.",
        }
        if code in acks:
            return acks[code]
        if code == "RC-03":
            m = db.execute(select(ForumMeeting).where(ForumMeeting.meeting_ref == ident)).scalar_one()
            return "Minutes approved at the following meeting and recorded in the minute book." if m.minutes_approved_at else None
        if code == "RC-06":
            f = db.execute(select(GovernanceForum).where(GovernanceForum.code == ident)).scalar_one()
            f.tor_last_reviewed = when
            return "Terms of reference reviewed and re-approved by the forum."
        if code in ("RC-07", "RC-08", "RC-09", "RC-10"):
            a = db.execute(select(GovernanceAction).where(GovernanceAction.action_ref == ident)).scalar_one()
            sec = self.people_by_id(self.forums["SE-TF" if a.governance_group == "SE" else "IE-TF"].secretary_id)
            if code == "RC-07":
                if a.owner_id is None:
                    m = a.meeting_id and db.get(ForumMeeting, a.meeting_id)
                    f = m and db.get(GovernanceForum, m.forum_id)
                    owner = next((mem.stakeholder_id for mem in f.members if mem.voting and mem.role != "Chair"), None) if f else None
                    owner = owner or self.forums["SE-TF" if a.governance_group == "SE" else "IE-TF"].secretary_id
                    a.owner_id = owner
                    a.history = [*a.history, {"date": when.isoformat(), "change": "owner", "from": None, "to": owner, "by": sec,
                                              "reason": "Owner confirmed by the Chair"}]
                return "Owner confirmed by the Chair and recorded in the action log."
            if code == "RC-08":
                if a.closed_at and a.closed_at <= when:
                    return "Action closed before escalation was required."
                if not a.escalated_at:
                    mf = a.meeting_id and db.get(GovernanceForum, db.get(ForumMeeting, a.meeting_id).forum_id)
                    target = T.escalation_code(a.source, a.governance_group, mf or None)
                    a.escalated_to_forum_id, a.escalated_at = self.forums[target].id, when
                    a.history = [*a.history, {"date": when.isoformat(), "change": "escalated", "to": target, "by": sec,
                                              "reason": "Escalated after record check"}]
                    return f"Escalated to {target} on {when.isoformat()}."
                return "Action already escalated."
            if code == "RC-09":
                a.closure_evidence = rng.choice(EVIDENCE) + " (filed retrospectively)"
                return "Closure evidence obtained from the owner and filed."
            a.history = [*a.history, {"date": when.isoformat(), "change": "rebaseline", "by": sec,
                                      "reason": "Re-baseline approved by the forum"}]
            return "Re-baseline approved by the forum and recorded in the minutes."
        if code in ("RC-11", "RC-12"):
            kcode, g, per = ident.split(":")
            kpi = self.kpis[kcode]
            v = db.execute(select(KpiValue).where(KpiValue.kpi_id == kpi.id, KpiValue.governance_group == g, KpiValue.period == per)).scalar_one_or_none()
            if code == "RC-11":
                if v is None:
                    return "KPI owner confirmed a source system outage; the value is marked not available for the month."
                return "KPI owner reminded of the 4th business day submission deadline."
            snap = T.load_snapshot(db)
            derived = T.derive_kpi(snap, kpi.derivation, g, per)
            old = v.value
            v.value, v.rag = derived, T.rag_for(kpi, derived)
            v.comment = (v.comment + " " if v.comment else "") + f"Restated on {when.isoformat()}: the pack reported {old:g}."
            return "KPI corrected to the source records and a pack addendum issued."
        if code == "RC-14":
            return None  # the PMO is still chasing the project for its report
        if code in ("RC-16", "RC-17"):
            iss = db.execute(select(AuditIssue).where(AuditIssue.issue_ref == ident)).scalar_one()
            if code == "RC-17":
                iss.validated_by_audit, iss.validated_at = True, when
                return "Internal Audit validation obtained and filed."
            if iss.closed_at and iss.closed_at <= when:
                return "Issue closed."
            new_due = max(iss.revised_due or when, when) + timedelta(days=60)
            iss.revised_due, iss.extension_approved = new_due, True
            forum = "SE-MB" if iss.governance_group == "SE" else "IE-BAC"
            return f"Extension to {new_due.isoformat()} approved by {forum} with Internal Audit agreement."
        if code == "RC-19":
            self.action_n = db.execute(select(func.count()).select_from(GovernanceAction)).scalar_one()
            t = db.execute(select(ResilienceTest).where(ResilienceTest.test_ref == ident)).scalar_one()
            fn = db.get(CriticalFunction, t.function_id)
            a = self._new_action("Resilience", fn.governance_group, self.entity_code(fn.legal_entity_id),
                                 f"Bring {fn.name.lower()} recovery within the {fn.impact_tolerance_hours:g}-hour impact tolerance",
                                 self.people_by_id(fn.owner_id), when, when + timedelta(days=60), "High", resilience_test_id=t.id)
            db.flush()
            return f"Remediation action {a.action_ref} raised."
        if code == "RC-20":
            return None  # closes when the planned exit test is performed
        if code == "RC-21":
            if ident.startswith("SO-"):
                return None
            s = db.execute(select(TechStrategy).where(TechStrategy.code == ident)).scalar_one()
            s.last_reviewed = when
            return "Strategy reviewed by the forum; refresh scheduled."
        return None


def seed_tech_governance(db: Session, random_seed: int, today: date) -> dict:
    rng = random.Random(random_seed * 7 + 11)
    gen = _Gen(db, rng, today)
    gen.reference()
    gen.meetings_calendar()
    gen.portfolio()
    gen.incidents_and_tests()
    gen.audit_issues()
    gen.forum_actions()
    db.flush()
    gen.kpi_values()
    gen.minutes()
    audit = AuditTrail(db)
    counts = {
        "legal_entities": len(gen.entities), "forums": len(gen.forums), "meetings": len(gen.meetings),
        "kpis": len(gen.kpis), "projects": len(gen.projects), "critical_functions": len(gen.functions),
        "ict_providers": len(gen.providers), "incidents": len(gen.incidents), "audit_issues": len(gen.issues),
    }
    audit.record(actor="system", action="TECH_GOVERNANCE_INITIALISED", entity_type="System", entity_id="technology-governance",
                 details=counts, timestamp=datetime.combine(today, time(20, 0)))
    gen.replay_record_checks(audit)
    db.commit()
    return counts
