"""Technology governance: DORA engine, record checks, KPIs, action and meeting workflows, API shapes and documents."""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.engine import dora
from app.models import ForumMeeting, GovernanceAction, IctIncident, KpiValue, RecordCheck, RecordCheckResult, Stakeholder
from app.services import techgov as T
from app.services.techgov_reports import kpi_value_as_of

SNAPSHOT = date(2026, 11, 26)
F = dora.IncidentFacts


def _person(db, title_prefix: str) -> Stakeholder:
    return db.execute(select(Stakeholder).where(Stakeholder.title.like(f"{title_prefix}%")).order_by(Stakeholder.id)).scalars().first()


def _meeting(db, ref: str) -> ForumMeeting:
    return db.execute(select(ForumMeeting).where(ForumMeeting.meeting_ref == ref)).scalar_one()


def _evidence(db, code: str, as_of: date) -> list[dict]:
    r = db.execute(select(RecordCheckResult).join(RecordCheck, RecordCheck.id == RecordCheckResult.check_id)
                   .where(RecordCheck.code == code, RecordCheckResult.as_of == as_of)).scalar_one()
    return r.evidence


# ------------------------------------------------------------------ scale
def test_metrics_include_technology_governance(client):
    m = client.get("/api/metrics").json()
    assert m["legal_entities"] == 8
    assert m["governance_forums"] == 7
    assert m["forum_meetings"] == 44
    assert m["kpi_definitions"] == 16
    assert m["record_checks"] == 21
    assert m["technology_governance_entities"] == 22
    assert m["database_entities"] == 47
    assert (m["tech_projects"], m["critical_functions"], m["ict_providers"]) == (18, 12, 20)
    assert (m["ict_incidents"], m["audit_issues"], m["resilience_tests"]) == (48, 32, 24)
    assert m["record_check_results"] >= 21 * 11
    assert m["governance_actions"] >= 200 and m["kpi_values"] >= 300 and m["agenda_items"] >= 300


# ------------------------------------------------------------------ DORA engine
def test_dora_gate_not_met_is_never_major():
    c = dora.classify(F(critical_service=False, clients_pct=50, member_states=3, economic_impact_eur=1e6))
    assert not c.major and not c.gate_met and c.route == "critical services not affected"
    assert {"clients", "geographic", "economic"} <= set(c.criteria_met)


def test_dora_malicious_access_meets_the_gate_on_its_own():
    # Delegated Regulation 2024/1772 Art. 6(c): a successful malicious unauthorised access counts as affecting critical services
    c = dora.classify(F(critical_service=False, malicious_access=True, data_loss=True))
    assert c.major and c.gate_met and c.route == "malicious access"


def test_dora_malicious_access_is_major_on_its_own():
    c = dora.classify(F(critical_service=True, malicious_access=True))
    assert c.major and c.route == "malicious access" and c.criteria_met[0] == "malicious_access"


def test_dora_two_thresholds_are_needed():
    assert dora.classify(F(critical_service=True, clients_pct=10.5, member_states=2)).route == "two or more thresholds"
    one = dora.classify(F(critical_service=True, economic_impact_eur=250_000))
    assert not one.major and one.route == "fewer than two thresholds" and one.criteria_met == ["economic"]


@pytest.mark.parametrize("field,at,over", [
    ("clients_pct", 10, 10.01), ("clients_affected", 100_000, 100_001), ("counterparts_pct", 30, 30.1),
    ("transactions_pct", 10, 10.1), ("duration_hours", 24, 24.1), ("downtime_hours", 2, 2.1), ("economic_impact_eur", 100_000, 100_001),
])
def test_dora_thresholds_must_be_exceeded(field, at, over):
    assert dora.thresholds_met(F(critical_service=True, **{field: at}))[0] == []
    assert len(dora.thresholds_met(F(critical_service=True, **{field: over}))[0]) == 1


def test_dora_geography_and_downtime_rules():
    assert dora.thresholds_met(F(critical_service=True, member_states=1))[0] == []
    assert dora.thresholds_met(F(critical_service=True, member_states=2))[0] == ["geographic"]
    # downtime counts only for services supporting critical or important functions
    assert dora.thresholds_met(F(critical_service=False, downtime_hours=6))[0] == []


def test_dora_reporting_deadlines():
    det = datetime(2026, 3, 2, 8, 0)
    assert dora.initial_deadline(det, det + timedelta(hours=2)) == det + timedelta(hours=6)  # 4h after classification
    assert dora.initial_deadline(det, det + timedelta(hours=22)) == det + timedelta(hours=24)  # capped at 24h after awareness
    assert dora.initial_deadline(det, det + timedelta(hours=30)) == det + timedelta(hours=34)  # late classification: 4h after it
    sent = det + timedelta(hours=5)
    d = dora.deadlines(det, det + timedelta(hours=2), initial_sent=sent, intermediate_sent=sent + timedelta(hours=70))
    assert d["intermediate"] == sent + timedelta(hours=72)
    assert d["final"] == datetime(2026, 4, 5, 11, 0)  # one month after the intermediate report
    assert dora.add_months(datetime(2026, 1, 31, 9), 1) == datetime(2026, 2, 28, 9)


def test_dora_classify_endpoint(client, analyst):
    assert client.post("/api/tech/dora/classify", json={"critical_service": True}).status_code == 401
    r = client.post("/api/tech/dora/classify", headers=analyst, json={
        "critical_service": True, "clients_affected": 150000, "downtime_hours": 3,
        "detected_at": "2026-07-08T07:05:00", "classified_at": "2026-07-08T08:35:00"})
    body = r.json()
    assert r.status_code == 200 and body["major"] and body["route"] == "two or more thresholds"
    assert body["deadlines"]["initial"] == "2026-07-08T12:35:00"
    assert body["criteria_labels"][0].startswith("Clients")
    assert client.post("/api/tech/dora/classify", headers=analyst, json={"critical_service": True, "clients_pct": 150}).status_code == 422
    minor = client.post("/api/tech/dora/classify", headers=analyst, json={"critical_service": False}).json()
    assert minor["major"] is False and minor["deadlines"] is None


def test_seeded_incidents_match_the_engine(db):
    incs = db.execute(select(IctIncident)).scalars().all()
    for i in incs:
        c = dora.classify(F(i.critical_service, i.clients_affected, i.clients_pct, i.counterparts_pct, i.transactions_pct, i.reputational,
                            i.duration_hours, i.downtime_hours, i.member_states, i.data_loss, i.malicious_access, i.economic_impact_eur))
        assert (i.classification == "Major") == c.major, i.incident_ref
        if c.major:
            assert i.initial_due == dora.initial_deadline(i.detected_at, i.classified_at)
    assert sum(1 for i in incs if i.classification == "Major") == 4


# ------------------------------------------------------------------ dates and KPIs
def test_business_day_helpers():
    assert T.add_business_days(date(2026, 11, 27), 1) == date(2026, 11, 30)  # Friday -> Monday
    assert T.add_business_days(date(2026, 11, 30), -1) == date(2026, 11, 27)
    assert T.business_days_between(date(2026, 11, 27), date(2026, 12, 4)) == 5
    assert T.kpi_deadline("2026-10") == date(2026, 11, 5)
    assert T.periods_between("2026-11", "2027-02") == ["2026-11", "2026-12", "2027-01", "2027-02"]


def test_derived_kpis_agree_with_records_except_known_errors(db):
    snap = T.load_snapshot(db)
    injected = {("TK-09", "SE", "2026-03"), ("TK-10", "IE", "2026-06"), ("TK-08", "SE", "2026-08"), ("TK-14", "IE", "2026-10")}
    mismatches = set()
    for v in snap.kpi_values:
        k = snap.kpi_by_id[v.kpi_id]
        if not k.derived:
            continue
        derived = T.derive_kpi(snap, k.derivation, v.governance_group, v.period)
        assert derived is not None
        if "Restated" in (v.comment or ""):
            assert T.kpi_matches(k, v.value, derived), (k.code, v.governance_group, v.period)
        elif not T.kpi_matches(k, v.value, derived):
            mismatches.add((k.code, v.governance_group, v.period))
    assert mismatches <= injected
    assert ("TK-14", "IE", "2026-10") in mismatches  # found by the final run, not yet restated


def test_restated_kpi_shows_the_original_value_in_earlier_packs(db):
    snap = T.load_snapshot(db)
    restated = [v for v in snap.kpi_values if "Restated on" in (v.comment or "")]
    if not restated:
        pytest.skip("no KPI was restated in this seed")
    v = restated[0]
    k = snap.kpi_by_id[v.kpi_id]
    when = date.fromisoformat(v.comment.split("Restated on ")[1][:10])
    before, _, comment = kpi_value_as_of(k, v, when - timedelta(days=1))
    after, _, _ = kpi_value_as_of(k, v, when)
    assert after == v.value and before != v.value and "Restated" not in comment


# ------------------------------------------------------------------ record checks
def test_record_checks_find_the_injected_defects(db):
    assert any(e["ref"] == "IE-TF-2026-08" for e in _evidence(db, "RC-04", date(2026, 8, 31)))  # decisions while inquorate
    assert any(e["ref"] == "TK-14 IE 2026-10" for e in _evidence(db, "RC-12", SNAPSHOT))  # KPI transcription error
    assert any(e["ref"] == "ICT-06" and "No documented exit plan" in e["reason"] for e in _evidence(db, "RC-20", SNAPSHOT))
    assert any(e["ref"] == "SO-SE-05" for e in _evidence(db, "RC-21", SNAPSHOT))  # objective with no project
    assert any(e["ref"] == "TP-IE-06 2026-10" for e in _evidence(db, "RC-15", SNAPSHOT))  # Green despite overspend and slip
    majors = db.execute(select(IctIncident).where(IctIncident.classification == "Major")).scalars().all()
    late = [i.incident_ref for i in majors if i.initial_sent > i.initial_due]
    assert len(late) == 1 and [e["ref"] for e in _evidence(db, "RC-18", SNAPSHOT)] == late
    runs = db.execute(select(RecordCheckResult.as_of).distinct()).scalars().all()
    assert len(runs) == 11 and max(runs) == SNAPSHOT


def test_record_check_follow_ups_are_raised_once_and_close(db):
    fus = db.execute(select(GovernanceAction).where(GovernanceAction.source == "Record Check")).scalars().all()
    assert len(fus) >= 50
    assert all(a.dedup_key and a.record_check_code and a.owner_id and a.due_date for a in fus)
    keys = [a.dedup_key for a in fus]
    assert len(keys) == len(set(keys))  # an exception is never followed up twice
    assert any((a.closure_evidence or "").startswith("Auto-closed") for a in fus)  # closed by a later passing run
    assert any(a.status == "Closed" and not (a.closure_evidence or "").startswith("Auto-closed") for a in fus)  # closed by the team
    assert all((a.closure_evidence or "").strip() for a in fus if a.status == "Closed")


def test_record_check_run_endpoint_is_idempotent(client, analyst, auditor, db):
    assert client.post("/api/tech/record-checks/run", headers=auditor, json={}).status_code == 403
    assert client.post("/api/tech/record-checks/run", headers=analyst, json={"as_of": "2099-01-01"}).status_code == 422
    before = db.execute(select(func.count()).select_from(RecordCheckResult)).scalar_one()
    r1 = client.post("/api/tech/record-checks/run", headers=analyst, json={"as_of": SNAPSHOT.isoformat()})
    assert r1.status_code == 200 and r1.json()["checks"] == 21 and r1.json()["records_tested"] > 500
    r2 = client.post("/api/tech/record-checks/run", headers=analyst, json={"as_of": SNAPSHOT.isoformat()}).json()
    assert r2["follow_ups_created"] == 0 and r2["exceptions"] == r1.json()["exceptions"]
    db.expire_all()
    assert db.execute(select(func.count()).select_from(RecordCheckResult)).scalar_one() == before
    assert db.execute(select(func.count()).select_from(RecordCheckResult).where(RecordCheckResult.as_of == SNAPSHOT)).scalar_one() == 21
    assert T.reporting_date(db) == SNAPSHOT


# ------------------------------------------------------------------ action log workflow
def test_action_workflow(client, analyst, auditor, db):
    owner = _person(db, "Head of IT Operations, Ireland")
    meeting = _meeting(db, "IE-TF-2026-10")
    body = {"governance_group": "IE", "title": "Confirm the recovery plan for the payments failover test", "owner_id": owner.id,
            "due_date": "2027-01-29", "priority": "High", "meeting_id": meeting.id}
    assert client.post("/api/tech/actions", headers=auditor, json=body).status_code == 403
    assert client.post("/api/tech/actions", headers=analyst, json=body | {"owner_id": 999999}).status_code == 422
    r = client.post("/api/tech/actions", headers=analyst, json=body)
    assert r.status_code == 201, r.text
    a = r.json()
    try:
        assert a["action_ref"].startswith("GA-") and a["status"] == "Open" and a["meeting_ref"] == "IE-TF-2026-10"
        url = f"/api/tech/actions/{a['id']}"
        assert client.patch(url, headers=auditor, json={"status": "Closed", "closure_evidence": "x"}).status_code == 403
        r = client.patch(url, headers=analyst, json={"status": "Closed"})
        assert r.status_code == 422 and "evidence" in r.json()["detail"].lower()
        assert client.patch(url, headers=analyst, json={"due_date": "2027-02-26"}).status_code == 422  # a reason is required
        upd = client.patch(url, headers=analyst, json={"due_date": "2027-02-26", "reason": "Vendor dependency"}).json()
        assert upd["due_date"] == "2027-02-26" and upd["original_due_date"] == "2027-01-29" and upd["extension_count"] == 1
        assert any(h["change"] == "due_date" and h["reason"] == "Vendor dependency" for h in upd["history"])
        esc = client.patch(url, headers=analyst, json={"escalate": True}).json()
        assert esc["escalated_to"] == "IE-BRC" and esc["escalated_at"]  # the parent of the Ireland Technology Forum
        assert client.patch(url, headers=analyst, json={"rebaseline": True}).status_code == 422
        closed = client.patch(url, headers=analyst, json={"status": "Closed", "closure_evidence": "Plan approved at IE-TF-2026-12"}).json()
        assert closed["status"] == "Closed" and closed["closed_at"] and closed["closure_evidence"]
        assert client.patch(url, headers=analyst, json={"status": "Open"}).status_code == 422  # reopening needs a reason
        reopened = client.patch(url, headers=analyst, json={"status": "Open", "reason": "Evidence rejected by Internal Audit"}).json()
        assert reopened["status"] == "Open" and reopened["closed_at"] is None
        assert client.patch("/api/tech/actions/999999", headers=analyst, json={"status": "Open"}).status_code == 404
    finally:
        db.delete(db.get(GovernanceAction, a["id"]))
        db.commit()


def test_escalation_routes():
    assert T.escalation_code("Audit", "IE") == "IE-BAC"
    assert T.escalation_code("Audit", "SE") == "SE-MB"
    assert T.escalation_code("Resilience", "SE") == "SE-ORC"
    assert T.escalation_code("Forum", "IE") == "IE-TF"


# ------------------------------------------------------------------ meeting workflow
def test_meeting_workflow(client, analyst, auditor, db):
    sched, held = _meeting(db, "IE-BRC-2026-12"), _meeting(db, "SE-TF-2026-11")
    saved = {m.id: (m.status, m.pack_issued_at, m.pack_version, m.minutes_circulated_at, m.minutes_approved_at) for m in (sched, held)}
    try:
        assert client.post(f"/api/tech/meetings/{sched.id}/issue-pack", headers=auditor).status_code == 403
        r = client.post(f"/api/tech/meetings/{sched.id}/issue-pack", headers=analyst)
        assert r.status_code == 200 and r.json()["status"] == "Pack Issued" and r.json()["pack_version"] == "v1.0"
        assert client.post(f"/api/tech/meetings/{sched.id}/issue-pack", headers=analyst).json()["pack_version"] == "v1.1"
        assert client.post(f"/api/tech/meetings/{sched.id}/circulate-minutes", headers=analyst).status_code == 409
        assert client.post(f"/api/tech/meetings/{sched.id}/approve-minutes", headers=analyst).status_code == 409
        assert client.post(f"/api/tech/meetings/{held.id}/issue-pack", headers=analyst).status_code == 409
        if held.minutes_circulated_at is None:
            assert client.post(f"/api/tech/meetings/{held.id}/approve-minutes", headers=analyst).status_code == 409
        r = client.post(f"/api/tech/meetings/{held.id}/circulate-minutes", headers=analyst)
        assert r.status_code == 200 and r.json()["minutes_circulated_at"]
        r = client.post(f"/api/tech/meetings/{held.id}/approve-minutes", headers=analyst)
        assert r.status_code == 200 and r.json()["status"] == "Minutes Approved" and r.json()["minutes_approved_at"]
        assert client.post(f"/api/tech/meetings/{held.id}/approve-minutes", headers=analyst).status_code == 409
        assert client.post("/api/tech/meetings/999999/issue-pack", headers=analyst).status_code == 404
    finally:
        db.expire_all()
        for mid, (status, issued, version, circulated, approved) in saved.items():
            m = db.get(ForumMeeting, mid)
            m.status, m.pack_issued_at, m.pack_version, m.minutes_circulated_at, m.minutes_approved_at = status, issued, version, circulated, approved
        db.commit()


# ------------------------------------------------------------------ API shapes
def test_endpoint_shapes(client, auditor):
    def get(path):
        r = client.get(path, headers=auditor)
        assert r.status_code == 200, (path, r.text)
        return r.json()

    assert client.get("/api/tech/summary").status_code == 401
    s = get("/api/tech/summary")
    assert s["reporting_date"] == SNAPSHOT.isoformat() and s["kpi_period"] == "2026-10"
    assert set(s["scorecard"]) == {"SE", "IE"} and all(len(v) == 16 for v in s["scorecard"].values())
    assert all(sum(s["rag_counts"][g].values()) == 16 for g in ("SE", "IE"))
    assert {"open", "overdue", "escalation_due", "by_source", "by_group"} <= set(s["actions"])
    assert s["resilience"]["major_incidents_ytd"] == 4 and s["resilience"]["late_notifications"] == 1
    assert len(s["record_checks"]["trend"]) == 11 and s["next_meetings"]
    forums = get("/api/tech/forums")
    assert len(forums) == 7 and all(f["members"] for f in forums)
    assert {f["code"]: f["parent_forum"] for f in forums} == {"SE-TF": "SE-MB", "IE-TF": "IE-BRC", "SE-ORC": "SE-MB", "SE-MB": None,
                                                              "IE-BRC": "IE-BOARD", "IE-BAC": "IE-BOARD", "IE-BOARD": None}
    meetings = get("/api/tech/meetings")
    assert len(meetings) == 44 and sum(1 for m in meetings if m["status"] in ("Held", "Minutes Approved")) == 39
    aug = next(m for m in meetings if m["meeting_ref"] == "IE-TF-2026-08")
    assert aug["quorum_met"] is False and aug["decisions"] >= 1
    d = get(f"/api/tech/meetings/{aug['id']}")
    assert d["agenda"] and d["attendance"] and d["minutes"] and d["previous_meeting_ref"] == "IE-TF-2026-07"
    assert d["agenda"][0]["start_time"] == "10:00"
    assert client.get("/api/tech/meetings/999999", headers=auditor).status_code == 404
    acts = get("/api/tech/actions")
    assert len(acts) >= 200 and {"overdue", "days_overdue", "history", "escalated_to", "meeting_ref"} <= set(acts[0])
    kp = get("/api/tech/kpis")
    assert len(kp["definitions"]) == 16 and kp["periods"][0] == "2026-01" and kp["periods"][-1] == "2026-10"
    strat = get("/api/tech/strategy")
    assert len(strat) == 2 and sum(len(x["objectives"]) for x in strat) == 11
    projects = get("/api/tech/projects")
    assert len(projects) == 18 and all(p["latest"] for p in projects)
    assert {p["code"] for p in projects if p["reconciliation_variance_pct"] is not None and abs(p["reconciliation_variance_pct"]) > 5} == {"TP-IE-01", "TP-IE-03"}
    res = get("/api/tech/resilience")
    assert (len(res["functions"]), len(res["tests"]), len(res["incidents"]), len(res["providers"])) == (12, 24, 48, 20)
    assert {p["code"]: p["exit_status"] for p in res["providers"]}["ICT-06"] == "No exit plan"
    assert sum(1 for t in res["tests"] if not t["within_tolerance"]) == 3
    issues = get("/api/tech/audit-issues")
    assert len(issues) == 32 and all({"effective_due", "past_due", "actions"} <= set(i) for i in issues)
    rc = get("/api/tech/record-checks")
    assert len(rc["checks"]) == 21 and len(rc["runs"]) == 11 and all(c["latest"] for c in rc["checks"])
    ents = get("/api/tech/entities")
    assert len(ents) == 8 and {e["governance_group"] for e in ents} == {"SE", "IE"}
    people = get("/api/stakeholders")
    assert {"open_actions", "forums"} <= set(people[0])
    assert any("IE-TF" in p["forums"] for p in people)


# ------------------------------------------------------------------ documents
def test_documents(client, analyst, auditor, db):
    meetings = {m["meeting_ref"]: m for m in client.get("/api/tech/meetings", headers=auditor).json()}
    held, sched = meetings["SE-TF-2026-11"], meetings["IE-TF-2026-12"]
    owner = _person(db, "Head of Cyber Security")
    r = client.post("/api/tech/actions", headers=analyst, json={
        "governance_group": "SE", "title": "<script>alert('x')</script> check escaping", "owner_id": owner.id,
        "due_date": "2027-03-31", "meeting_id": held["id"]})
    aid = r.json()["id"]
    try:
        assert client.get(f"/api/tech/meetings/{held['id']}/pack.html").status_code == 401
        pack = client.get(f"/api/tech/meetings/{held['id']}/pack.html", headers=auditor)
        assert pack.status_code == 200 and pack.headers["content-type"].startswith("text/html")
        for heading in ("Agenda", "Previous minutes and action log", "Technology KPI scorecard", "Strategic portfolio and Finance update",
                        "Operational resilience and ICT incidents", "Audit and regulatory issues", "Record checks", "Items for decision"):
            assert f">{heading}</h2>" in pack.text, heading
        assert "<svg" in pack.text and "Synthetic data for portfolio demonstration" in pack.text and "DRAFT" not in pack.text
        assert "<script" not in pack.text
        minutes = client.get(f"/api/tech/meetings/{held['id']}/minutes.html", headers=auditor).text
        assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;" in minutes and "<script>alert" not in minutes
        for heading in ("Attendance", "Minutes", "Decisions", "Actions"):
            assert f">{heading}</h2>" in minutes, heading
        committee = client.get(f"/api/tech/meetings/{meetings['IE-BAC-2026-11']['id']}/pack.html", headers=auditor).text
        assert ">Audit and regulatory issues</h2>" in committee and ">Strategic portfolio and Finance update</h2>" not in committee
        draft = client.get(f"/api/tech/meetings/{sched['id']}/pack.html", headers=auditor).text
        assert "DRAFT" in draft
        assert client.get(f"/api/tech/meetings/{sched['id']}/minutes.html", headers=auditor).status_code == 409
        for g in ("SE", "IE"):
            paper = client.get(f"/api/tech/reports/board-paper.html?group={g}", headers=auditor)
            assert paper.status_code == 200
            for heading in ("1. Executive summary", "2. Key metrics", "3. Top risks and issues", "4. Decisions and noting sought",
                            "Appendix: KPI scorecard"):
                assert heading in paper.text, heading
        assert client.get("/api/tech/reports/board-paper.html?group=XX", headers=auditor).status_code == 422
        wb = client.get("/api/tech/reports/governance-workbook.xlsx", headers=auditor)
        assert wb.status_code == 200 and wb.content[:2] == b"PK"
        book = load_workbook(io.BytesIO(wb.content), read_only=True)
        assert book.sheetnames == ["Summary", "KPI Scorecard", "KPI History", "Action Log", "Meetings", "Decisions", "Projects",
                                   "Finance Reconciliation", "ICT Incidents", "Resilience Tests", "ICT Third Parties", "Audit Issues", "Record Checks"]
        assert book["KPI History"].max_row > 300 and book["Record Checks"].max_row > 200
    finally:
        db.delete(db.get(GovernanceAction, aid))
        db.commit()


def test_every_meeting_document_renders(client, auditor, db):
    from app.services import techgov_reports as rep

    for m in db.execute(select(ForumMeeting)).scalars():
        html = rep.meeting_pack_html(db, m.id)
        assert html.startswith("<!DOCTYPE html>") and m.meeting_ref in html
        if m.status in ("Held", "Minutes Approved"):
            assert "Quorum" in rep.minutes_html(db, m.id)
    assert db.execute(select(func.count()).select_from(KpiValue)).scalar_one() > 0
