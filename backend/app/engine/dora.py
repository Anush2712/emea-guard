"""DORA major ICT-related incident classification and reporting deadlines (simplified model).

Pure functions, no database. Mirrored in TypeScript for the static demo (frontend/src/demo/dora.ts)
and parity-tested in CI, like the access engine.

Classification: Commission Delegated Regulation (EU) 2024/1772, Articles 8 and 9.
* Gate: the incident affected critical services (Art. 6). A successful, malicious and unauthorised access to
  network and information systems counts as affecting critical services on its own (Art. 6(c)).
  Without the gate the incident is not major.
* If the gate is met, the incident is major when a successful, malicious and unauthorised access to
  network and information systems occurred that may result in data losses (Art. 9(5)(b)), or when
  the materiality thresholds of two or more other criteria are met.

Materiality thresholds modelled (Article 9):
  clients      more than 10% of the clients using the affected service, more than 100,000 clients,
               more than 30% of financial counterparts, or more than 10% of the daily average
               number or value of transactions
  reputational media attention, repeated complaints, a regulatory requirement likely to be missed
               or likely loss of clients (one flag in this model)
  duration     the incident lasted more than 24 hours, or a service supporting a critical or
               important function was down for more than 2 hours
  geographic   impact in two or more Member States
  data_loss    adverse impact on the availability, authenticity, integrity or confidentiality of data
  economic     direct and indirect costs and losses above EUR 100,000

Reporting deadlines: Commission Delegated Regulation (EU) 2025/301, Article 5. The entities here are
credit institutions, so the weekend and bank-holiday relief does not apply to the initial notification
or the intermediate report.
  initial      within 4 hours of classification as major and no later than 24 hours after becoming
               aware; if classified more than 24 hours after awareness, within 4 hours of classification
  intermediate within 72 hours of the initial notification
  final        within one month of the (latest) intermediate report

Simplifications: one reputational flag stands for the four reputational indicators; "critical services"
is one flag (services needing authorisation, Art. 6(b), are not modelled separately); relevant clients or
counterparts (Art. 9(1)(f)), recurring incidents and significant cyber threats are not modelled; not legal advice.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import datetime, timedelta

CLIENTS_PCT = 10.0
CLIENTS_ABS = 100_000
COUNTERPARTS_PCT = 30.0
TRANSACTIONS_PCT = 10.0
DURATION_HOURS = 24.0
DOWNTIME_HOURS = 2.0
MEMBER_STATES = 2
ECONOMIC_EUR = 100_000.0

CRITERIA_LABELS = {
    "clients": "Clients, financial counterparts and transactions",
    "reputational": "Reputational impact",
    "duration": "Duration and service downtime",
    "geographic": "Geographical spread",
    "data_loss": "Data losses",
    "economic": "Economic impact",
    "malicious_access": "Malicious unauthorised access (may result in data losses)",
}


@dataclass
class IncidentFacts:
    critical_service: bool
    clients_affected: int = 0
    clients_pct: float = 0.0
    counterparts_pct: float = 0.0
    transactions_pct: float = 0.0
    reputational: bool = False
    duration_hours: float = 0.0
    downtime_hours: float = 0.0
    member_states: int = 1
    data_loss: bool = False
    malicious_access: bool = False
    economic_impact_eur: float = 0.0


@dataclass
class Classification:
    major: bool
    gate_met: bool
    route: str  # "malicious access" | "two or more thresholds" | "fewer than two thresholds" | "critical services not affected"
    criteria_met: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def thresholds_met(f: IncidentFacts) -> tuple[list[str], list[str]]:
    """The 'other' criteria whose materiality thresholds are met (malicious access is handled separately)."""
    met: list[str] = []
    why: list[str] = []
    client_hits = []
    if f.clients_pct > CLIENTS_PCT:
        client_hits.append(f"{f.clients_pct:g}% of clients (> {CLIENTS_PCT:g}%)")
    if f.clients_affected > CLIENTS_ABS:
        client_hits.append(f"{f.clients_affected:,} clients (> {CLIENTS_ABS:,})")
    if f.counterparts_pct > COUNTERPARTS_PCT:
        client_hits.append(f"{f.counterparts_pct:g}% of counterparts (> {COUNTERPARTS_PCT:g}%)")
    if f.transactions_pct > TRANSACTIONS_PCT:
        client_hits.append(f"{f.transactions_pct:g}% of daily transactions (> {TRANSACTIONS_PCT:g}%)")
    if client_hits:
        met.append("clients")
        why.append("Clients: " + "; ".join(client_hits))
    if f.reputational:
        met.append("reputational")
        why.append("Reputational impact reported (media, complaints, regulatory or client loss)")
    dur = []
    if f.duration_hours > DURATION_HOURS:
        dur.append(f"lasted {f.duration_hours:g}h (> {DURATION_HOURS:g}h)")
    if f.critical_service and f.downtime_hours > DOWNTIME_HOURS:
        dur.append(f"critical service down {f.downtime_hours:g}h (> {DOWNTIME_HOURS:g}h)")
    if dur:
        met.append("duration")
        why.append("Duration: " + "; ".join(dur))
    if f.member_states >= MEMBER_STATES:
        met.append("geographic")
        why.append(f"Geographical spread: {f.member_states} Member States (>= {MEMBER_STATES})")
    if f.data_loss:
        met.append("data_loss")
        why.append("Data losses: availability, authenticity, integrity or confidentiality affected")
    if f.economic_impact_eur > ECONOMIC_EUR:
        met.append("economic")
        why.append(f"Economic impact EUR {f.economic_impact_eur:,.0f} (> EUR {ECONOMIC_EUR:,.0f})")
    return met, why


def classify(f: IncidentFacts) -> Classification:
    met, why = thresholds_met(f)
    if f.malicious_access:  # Art. 6(c) meets the gate and Art. 8(1)(a) makes it major
        return Classification(True, True, "malicious access", ["malicious_access", *met],
                              ["A successful, malicious and unauthorised access occurred that may result in data losses; "
                               "it counts as affecting critical services."] + why)
    if not f.critical_service:
        return Classification(False, False, "critical services not affected", met,
                              ["Critical services were not affected, so the incident cannot be major."] + why)
    if len(met) >= 2:
        return Classification(True, True, "two or more thresholds", met,
                              [f"Critical services affected and {len(met)} materiality thresholds met."] + why)
    return Classification(False, True, "fewer than two thresholds", met,
                          [f"Critical services affected but only {len(met)} materiality threshold(s) met (2 needed)."] + why)


def add_months(d: datetime, months: int) -> datetime:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def initial_deadline(detected_at: datetime, classified_at: datetime) -> datetime:
    if classified_at - detected_at <= timedelta(hours=24):
        return min(classified_at + timedelta(hours=4), detected_at + timedelta(hours=24))
    return classified_at + timedelta(hours=4)


def intermediate_deadline(initial_sent: datetime) -> datetime:
    return initial_sent + timedelta(hours=72)


def final_deadline(intermediate_sent: datetime) -> datetime:
    return add_months(intermediate_sent, 1)


def deadlines(detected_at: datetime, classified_at: datetime, initial_sent: datetime | None = None,
              intermediate_sent: datetime | None = None) -> dict[str, datetime]:
    """Due times for the three reports; later reports chain from the actual (or due) earlier submission."""
    initial = initial_deadline(detected_at, classified_at)
    inter = intermediate_deadline(initial_sent or initial)
    final = final_deadline(intermediate_sent or inter)
    return {"initial": initial, "intermediate": inter, "final": final}
