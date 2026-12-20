# Technology governance module

> **Simplified and synthetic.** The legal entities, people, providers and figures are fictional ("EMEA Guard Bank"). Regulatory references point to real instruments so the model is realistic, but the rules are a simplified model built for demonstration. This is not legal advice and not a statement of any institution's compliance position.

This document is the reference for the technology governance module: what it models, the rules it applies and where each rule lives in the code. Every rule below is taken from the code; if the two ever disagree, the code wins.

| Code | What it holds |
|---|---|
| `backend/app/models.py` | 22 technology governance entities (`TECH_GOVERNANCE_ENTITIES`) |
| `backend/app/services/techgov.py` | dates and business days, RAG (Red, Amber, Green) rules, action log rules, KPI derivation, the 21 record checks and the run that raises follow-up actions |
| `backend/app/engine/dora.py` | pure DORA (Digital Operational Resilience Act) incident classification and reporting deadlines |
| `backend/app/services/techgov_reports.py` | meeting packs, minutes, board papers and the governance workbook |
| `backend/app/routers/techgov.py` | the `/api/tech` endpoints |
| `backend/app/seed/techgov_reference.py`, `backend/app/seed/techgov.py` | reference data and the 2026 replay |

## Purpose and scope

The module supports the technology governance function of a bank's EU legal entity, a Societas Europaea (SE) with EU branches, and of its Irish entities. It covers the day-to-day work of that function:

- coordinating the technology forums: key performance indicators (KPIs), agendas, meeting packs, minutes, decisions, attendance and the action log, with complete and accurate records;
- preparing technology updates for senior management, boards and governance committees;
- keeping the technology strategies of the SE and the Irish entities current, with measurable objectives;
- monitoring strategic technology projects with Finance, Product and the business, including a reconciliation of project actuals to the Finance ledger;
- tracking audit, regulatory and self-identified issues and their remediation actions;
- operational resilience under the EU framework: critical or important functions with impact tolerances, scenario testing, an information and communication technology (ICT) incident register classified with the DORA criteria, and an ICT third-party register with exit plans;
- finding discrepancies in the governance records themselves, raising follow-up actions and escalating what is overdue.

## Legal entities and governance groups

Every record belongs to one of two governance groups. The group decides which technology forum oversees it, whose KPIs it feeds and who follows up its exceptions.

| Code | Legal entity | Type | Jurisdiction | Parent | Group | Regulators (simplified) | In DORA scope |
|---|---|---|---|---|---|---|---|
| `EGB-SE` | EMEA Guard Bank SE | Societas Europaea | DE | | SE | European Central Bank (ECB, Single Supervisory Mechanism), BaFin | yes |
| `EGB-SE-PAR` | EMEA Guard Bank SE, Paris Branch | EU branch | FR | `EGB-SE` | SE | ECB (home), ACPR (host) | yes |
| `EGB-SE-AMS` | EMEA Guard Bank SE, Amsterdam Branch | EU branch | NL | `EGB-SE` | SE | ECB (home), DNB and AFM (host) | yes |
| `EGB-SE-LUX` | EMEA Guard Bank SE, Luxembourg Branch | EU branch | LU | `EGB-SE` | SE | ECB (home), CSSF (host) | yes |
| `EGB-SE-DUB` | EMEA Guard Bank SE, Dublin Branch | EU branch | IE | `EGB-SE` | IE | ECB (home), Central Bank of Ireland (host) | yes |
| `EGB-IRL` | EMEA Guard Bank (Ireland) plc | Public limited company | IE | | IE | Central Bank of Ireland | yes |
| `EGFS-IRL` | EMEA Guard Fund Services (Ireland) Limited | Private limited company | IE | | IE | Central Bank of Ireland | yes |
| `EGTS-IRL` | EMEA Guard Technology Services Ireland Limited | Private limited company | IE | | IE | not authorised (intra-group ICT service provider) | no |

- **SE group:** the SE and its Paris, Amsterdam and Luxembourg branches, overseen by the SE Technology Forum.
- **IE group:** the Irish entities and the SE Dublin Branch, overseen locally by the Ireland Technology Forum.

41 people (technology, business, Finance, Product, risk, compliance, audit, board members and the two Technology Governance Analysts who act as forum secretaries) are added to the stakeholder register alongside the data governance stakeholders.

## Forums, calendar and escalation

| Code | Forum | Type | Group | Chair | Secretary | Frequency | Quorum | Escalates to |
|---|---|---|---|---|---|---|---|---|
| `SE-TF` | EMEA Guard Bank SE Technology Forum | Technology Forum | SE | Chief Technology Officer, SE | Technology Governance Analyst, SE | Monthly | 5 | `SE-MB` |
| `IE-TF` | Ireland Technology Forum | Technology Forum | IE | Chief Technology Officer, Ireland | Technology Governance Analyst, Ireland | Monthly | 5 | `IE-BRC` |
| `SE-ORC` | EMEA Guard Bank SE Operational Resilience Committee | Committee | SE | Chief Operating Officer, SE | Technology Governance Analyst, SE | Quarterly | 3 | `SE-MB` |
| `SE-MB` | EMEA Guard Bank SE Management Board | Board | SE | Chief Executive Officer, SE | Company Secretary, SE | Quarterly (technology items) | 4 | none |
| `IE-BRC` | EMEA Guard Bank (Ireland) plc Board Risk Committee | Committee | IE | Independent non-executive director | Company Secretary, Ireland | Quarterly | 3 | `IE-BOARD` |
| `IE-BAC` | EMEA Guard Bank (Ireland) plc Board Audit Committee | Committee | IE | Independent non-executive director | Company Secretary, Ireland | Quarterly | 3 | `IE-BOARD` |
| `IE-BOARD` | EMEA Guard Bank (Ireland) plc Board of Directors | Board | IE | Independent non-executive chair | Company Secretary, Ireland | Quarterly | 4 | none |

Each forum has members with a role (Chair, Member, Standing attendee or Secretary) and a voting flag. Standing attendees (Internal Audit, Compliance, external audit, executives attending board committees) and secretaries do not vote. The seed records 66 memberships.

**2026 calendar** (`SCHEDULE` in `seed/techgov.py`):

| Forum | Meeting days |
|---|---|
| `SE-TF` | third Thursday of every month |
| `IE-TF` | fourth Tuesday of every month |
| `SE-ORC` | last Wednesday of February, May, August and November |
| `IE-BAC` | third Wednesday of February, May, August and November |
| `SE-MB` | last Monday of March, June and September; second Monday of December |
| `IE-BRC` | second Thursday of March, June, September and December |
| `IE-BOARD` | last Thursday of March, June and September; third Thursday of December |

That gives 44 meetings in 2026: 39 held by the snapshot date (26 November 2026) and 5 scheduled for December.

**Escalation routes** (`escalation_code` in `services/techgov.py`):

1. An action raised at a meeting escalates to the parent of the forum that raised it (the forum itself if it has no parent).
2. An action not raised at a meeting escalates by source: Audit actions to `SE-MB` (SE) or `IE-BAC` (IE); Resilience actions to `SE-ORC` (SE) or `IE-BRC` (IE); anything else to the group's Technology Forum.

## Meeting lifecycle and timeliness rules

A meeting moves through **Scheduled → Pack Issued → Held → Minutes Approved**.

| Rule | Value | Where |
|---|---|---|
| Pack due | 5 business days before the meeting (`pack_lead_days`) | `GovernanceForum.pack_lead_days` |
| Draft minutes due | 5 business days after the meeting (`minutes_days`) | `GovernanceForum.minutes_days` |
| Minutes approval | at the next meeting of the same forum | record check `RC-03` |
| Quorum | voting members present, or represented by a delegate, at least the forum's quorum | `MeetingAttendance`, `ForumMeeting.quorum_met` |
| Decisions | only at a quorate meeting | record check `RC-04` |
| Terms of reference | reviewed at least every 12 months | record check `RC-06` |
| Attendance | voting members attend or send a delegate to at least 75% of the year's meetings | record check `RC-05` |

Business days skip Saturdays and Sundays; public holidays are not modelled.

**Agendas.** A Technology Forum agenda has standing items (welcome and apologies; minutes and action log; KPI scorecard; strategic project portfolio and Finance update; operational resilience and ICT incidents; cyber security; audit, regulatory and self-identified issues; any other business), quarterly items in March, June, September and December (ICT third-party risk and the register of information; technology strategy progress; the quarterly update to the parent forum, for decision) and one rotating item for decision. The December SE Technology Forum adds the annual strategy refresh and the terms of reference review. Committee and board agendas carry the technology items only (for example "Escalations from the Technology Forum" or "Impact tolerance breaches"). Agenda items have a type (Standing, For Decision, For Noting, For Discussion), a presenter, a duration and, where a paper is tabled, a paper reference (`<meeting ref>/<item>`).

**Minutes** are generated from the records as they stood on the meeting date: the action log position (open, overdue, escalated, closed since the last meeting), the KPI scorecard for the previous month, the portfolio position and forecast against budget, incidents and scenario tests since the last meeting, open audit issues, third-party exit plan status and strategy objective status. Items for decision produce decision entries with a reference (`D-<meeting ref>-NN`). An inquorate meeting gets a minute that says so.

**Workflow in the API.** `POST /api/tech/meetings/{id}/issue-pack` records the pack (a re-issue bumps the version, v1.0 to v1.1), `circulate-minutes` records the draft minutes for a held meeting and `approve-minutes` approves them once circulated. Each step writes an entry to the hash-chained audit trail.

## The action log

One log holds every action, whatever raised it: **Forum** (raised at a meeting), **Audit** (remediation of an audit issue), **Resilience** (remediation of an impact tolerance breach), **Record Check** (follow-up of a discrepancy) and **Strategy**. Each action has an owner, a priority (Critical, High, Medium, Low), a raised date, an original and a current due date, a status (Open, In Progress, Closed), closure evidence, an extension count, an escalation target and date, and a history of every change (date, change, from, to, by whom, reason).

Rules enforced by `update_action` in `services/techgov.py` (the API returns HTTP 422 when a rule is broken):

| Rule | Detail |
|---|---|
| Closing needs evidence | An action cannot be closed without closure evidence. |
| Due date changes need a reason | The first due date is not an extension; every later change increments `extension_count`. |
| At most two extensions | A third extension needs a re-baseline approved by the forum, recorded as a `rebaseline` history entry with the decision in the reason (record check `RC-10`). |
| Reopening needs a reason | A closed action can be reopened only with a reason. |
| Escalation after 30 days | An action more than 30 days overdue must be escalated to the forum on its escalation route (record check `RC-08`). Record-check follow-ups are internal hygiene tasks and are excluded. |
| Audit trail | Every change is also written to the hash-chained audit log (`GOVERNANCE_ACTION_UPDATED`). |

**Looking back in time.** Because every change is dated, the platform can rebuild an action's state on any past date: the due date in force (`due_as_of`), whether it was open (`is_open_as_of`), how overdue it was, how many extensions it had and whether it had been escalated. Meeting minutes, KPI derivation and the monthly record-check runs all use this.

**Reporting date.** Overdue flags and other "as of today" views use the governance reporting date: the date of the latest record-check run, or today when no run exists. The seeded snapshot therefore reads as of 26 November 2026, and running the record checks moves the reporting date forward.

## KPIs

16 KPIs are reported monthly for each governance group. **Submitted** KPIs come from an owner's system of record (synthetic series in this model). **Derived** KPIs are recomputed by the platform from its own records, which is what record check `RC-12` compares against the value compiled into the pack.

| Code | KPI | Unit | Better when | Green | Amber | Type | Source or derivation |
|---|---|---|---|---|---|---|---|
| `TK-01` | Critical application availability | % | higher | ≥ 99.9 | ≥ 99.5 | Submitted | service monitoring |
| `TK-02` | Major ICT-related incidents (DORA) | count | lower | ≤ 0 | ≤ 1 | Derived | incidents classified Major and detected in the month |
| `TK-03` | Mean time to restore, priority 1 incidents | hours | lower | ≤ 4 | ≤ 8 | Submitted | IT (information technology) service management |
| `TK-04` | Change success rate | % | higher | ≥ 98 | ≥ 95 | Submitted | IT service management |
| `TK-05` | Emergency changes | % | lower | ≤ 5 | ≤ 8 | Submitted | IT service management |
| `TK-06` | Critical vulnerabilities past remediation SLA (service level agreement) | count | lower | ≤ 0 | ≤ 3 | Submitted | vulnerability scanning |
| `TK-07` | Critical patch compliance (30 days) | % | higher | ≥ 95 | ≥ 90 | Submitted | endpoint management |
| `TK-08` | Strategic projects reporting Green | % | higher | ≥ 70 | ≥ 50 | Derived | share of projects whose status report for the month is Green overall |
| `TK-09` | Overdue audit actions | count | lower | ≤ 0 | ≤ 2 | Derived | open Audit actions past their due date (as in force at month end) |
| `TK-10` | Overdue forum actions | count | lower | ≤ 2 | ≤ 5 | Derived | open Forum actions past their due date (as in force at month end) |
| `TK-11` | Scenario tests within impact tolerance (year to date) | % | higher | ≥ 90 | ≥ 75 | Derived | tests from 1 January to month end that recovered within tolerance |
| `TK-12` | Critical ICT providers with a tested exit plan | % | higher | ≥ 90 | ≥ 70 | Derived | critical providers with a documented exit plan and an exit test in the 365 days to month end |
| `TK-13` | End-of-life technology in the estate | % | lower | ≤ 5 | ≤ 10 | Submitted | technology asset inventory |
| `TK-14` | Portfolio forecast vs approved budget | % | lower | ≤ 5 | ≤ 10 | Derived | (sum of forecasts − sum of budgets) ÷ sum of budgets for projects reporting that month |
| `TK-15` | Major incidents notified on time (year to date) | % | higher | ≥ 100 | ≥ 90 | Derived | major incidents with an initial notification due in the year to date that met the deadline |
| `TK-16` | Disaster recovery tests passed (year to date) | % | higher | ≥ 95 | ≥ 85 | Submitted | disaster recovery test records |

- **RAG rule** (`rag_for`): for "higher is better", at least Green is Green, at least Amber is Amber, otherwise Red; for "lower is better", at most Green is Green, at most Amber is Amber, otherwise Red.
- **Submission deadline:** the 4th business day after month end (`kpi_deadline`).
- **Accuracy tolerance** for derived KPIs (`kpi_matches`): counts must match exactly; percentages may differ by less than 0.5 points.
- A derived KPI with nothing to measure (for example no scenario tests yet in the year) has no value for that month rather than a misleading zero.

## Technology strategy and the project portfolio

**Strategies.** Each group has a technology strategy with objectives that carry a metric, a baseline, a current value, a target and a target date:

| Code | Strategy | Horizon | Version | Approved by | Objectives |
|---|---|---|---|---|---|
| `TS-SE` | EMEA Guard Bank SE Technology Strategy 2025-2027 | 2025-2027 | 2.1 | `SE-MB` | 6: resilience and DORA, cloud, simplification, cyber security, data and artificial intelligence (AI), payments |
| `TS-IE` | Ireland Technology Strategy 2026-2028 | 2026-2028 | 1.0 | `IE-BOARD` | 5: operational resilience, core banking, fund services, third-party risk, data centre exit |

Objective status maps to RAG: On Track and Achieved are Green, At Risk is Amber, Off Track is Red. Strategies are reviewed at least every 12 months, and every objective should have at least one project delivering it (record check `RC-21`).

**Projects.** 18 strategic technology projects (10 SE, 8 IE). Each has a business sponsor, a technology lead, a product owner where a product is affected, a Finance partner, an approved budget (EUR thousands), a start date, a planned end date, a linked strategic objective and, where relevant, a regulatory driver (for example DORA Article 19 for the incident reporting platform). Each month the project submits a status report and Finance posts the month's actuals to the ledger.

| Status report field | Rule used in the seed |
|---|---|
| Budget RAG | forecast at completion ÷ budget: up to 1.05 Green, up to 1.10 Amber, above that Red |
| Schedule RAG | forecast end minus planned end: 0 days or less Green, up to 30 days Amber, more than 30 days Red |
| Scope RAG | reported by the project |
| Overall RAG | the worst of budget, schedule and scope |
| Phase | from percent complete: under 10 Initiation, under 25 Design, under 70 Build, under 90 Test, under 100 Deploy, 100 Closed |

Two checks keep the portfolio honest:

- **Reconciliation to the Finance ledger** (`RC-13`): the actuals a project reports must be within 5% of the cumulative ledger actuals to the same month.
- **RAG consistency** (`RC-15`): a project reporting Green must not be forecast more than 10% over budget or more than 30 days late.

## Operational resilience

### Critical or important functions

DORA uses the term "critical or important functions"; the Central Bank of Ireland's Cross-Industry Guidance on Operational Resilience (2021) uses "important business services". The model holds 12 (7 SE, 5 IE), each with an impact tolerance in hours, an owner, the supporting services it depends on and a last mapping review date. Examples: payment processing (4 hours), markets trade execution (2 hours), retail online and mobile banking (6 hours), fund administration and net asset value calculation (12 hours).

### Scenario tests

Each function is tested twice in 2026 (24 tests) with one of three test types: technical failover, severe-but-plausible simulation or tabletop. A test is within tolerance when the achieved recovery time is no longer than the impact tolerance. A breach needs a remediation action within 10 days (`RC-19`). Three 2026 tests breached tolerance.

### ICT incident register and DORA classification

`engine/dora.py` classifies an ICT-related incident as **major** using a simplified reading of Commission Delegated Regulation (EU) 2024/1772, Articles 8 and 9:

1. **Gate:** the incident affected critical services (Article 6). A successful, malicious and unauthorised access to network and information systems counts as affecting critical services on its own (Article 6(c)). Without the gate, it is not major whatever else happened.
2. If the gate is met, the incident is major when a successful, malicious and unauthorised access to network and information systems occurred that may result in data losses (Article 9(5)(b)), **or** when the materiality thresholds of **two or more** other criteria are met.

| Criterion | Threshold modelled |
|---|---|
| Clients, financial counterparts and transactions | more than 10% of clients using the affected service, more than 100,000 clients, more than 30% of financial counterparts, or more than 10% of the daily average number or value of transactions |
| Reputational impact | one flag standing for media attention, repeated complaints, a regulatory requirement likely to be missed or likely loss of clients |
| Duration and service downtime | the incident lasted more than 24 hours, or a service supporting a critical or important function was down for more than 2 hours |
| Geographical spread | impact in two or more Member States |
| Data losses | an adverse impact on the availability, authenticity, integrity or confidentiality of data |
| Economic impact | direct and indirect costs and losses above EUR 100,000 |

**Reporting deadlines** follow Commission Delegated Regulation (EU) 2025/301, Article 5:

| Report | Deadline modelled |
|---|---|
| Initial notification | within 4 hours of classification as major and no later than 24 hours after becoming aware of the incident; if classification happens more than 24 hours after awareness, within 4 hours of classification |
| Intermediate report | within 72 hours of the initial notification |
| Final report | within one month of the latest intermediate report |

The entities are credit institutions, so the weekend and bank-holiday relief in Article 5 is not applied to the initial notification or the intermediate report. Late reports are found by record check `RC-18` and feed KPI `TK-15`.

**Simplifications:** one reputational flag stands for the four reputational indicators; the "relevant clients or counterparts" limb of the clients criterion, recurring incidents and significant cyber threats are not modelled; deadlines chain from the actual earlier submission when there is one. Not legal advice.

The register holds 48 incidents for 2026, 4 of them major. `POST /api/tech/dora/classify` runs the same engine on any set of facts without storing anything and returns the decision, the criteria met, the reasons and, for a major incident, the three deadlines. The static demo runs a TypeScript mirror of this engine.

### ICT third-party register

A simplified register of information in the spirit of DORA Article 28(3), with one row per ICT third-party arrangement: provider, service, type (cloud, software, market infrastructure, market data, managed service, network, intra-group), the critical or important functions it supports, contract reference and end date, data locations, substitutability, risk rating, whether it is intra-group, the date the exit plan was documented and the history of exit plan tests. The Central Bank of Ireland's Cross-Industry Guidance on Outsourcing (2021) expects a similar register for outsourcing arrangements.

| Exit status | Meaning |
|---|---|
| Tested | the provider supports a critical or important function, has a documented exit plan and was tested in the last 12 months |
| Test overdue | the last exit test is more than 12 months old |
| Never tested | an exit plan exists but has never been tested |
| No exit plan | no exit plan documented |
| Not required | the provider supports no critical or important function |

The register holds 20 arrangements, 15 of which support critical or important functions.

## Audit and regulatory issues

Issues come from Internal Audit, External Audit, the Central Bank of Ireland, the ECB or are self-identified. Each has a rating (Critical, High, Medium, Low), an owner, an original due date and optionally a revised due date. The lifecycle is **Open → In Progress → Pending Validation → Closed**: management completes the remediation, Internal Audit validates it, and only then is the issue closed.

- The **effective due date** is the revised due date only when the extension has been approved; a proposed but unapproved revised date does not count (`RC-16`).
- An issue closed without Internal Audit validation is an exception (`RC-17`).
- Remediation actions sit in the action log with source Audit and feed KPI `TK-09`.

The register holds 32 issues: 18 Internal Audit, 5 External Audit, 5 regulatory and 4 self-identified.

## Record checks

21 automated checks test the governance records themselves. A run is "as of" a date and only looks at what existed and was known on that date.

| Code | Check | Area | Severity | Exception when |
|---|---|---|---|---|
| `RC-01` | Meeting packs issued on time | Forums | Medium | a pack due in the last 92 days was not issued, or was issued after its due date |
| `RC-02` | Draft minutes circulated on time | Forums | Medium | a meeting in the last 92 days whose minutes are due has none circulated, or they were circulated late |
| `RC-03` | Minutes approved at the next meeting | Forums | Low | minutes were not approved by the next meeting of the forum (next meeting in the last 92 days) |
| `RC-04` | Decisions taken only when quorate | Forums | High | a meeting in the last 92 days recorded decisions without a quorum |
| `RC-05` | Member attendance at least 75% | Forums | Low | a voting member attended (or sent a delegate to) less than 75% of the year's meetings, once at least 3 have been held |
| `RC-06` | Terms of reference reviewed annually | Forums | Medium | a forum's terms of reference are more than 12 months old |
| `RC-07` | Open actions have an owner and a due date | Actions | High | an open action has no owner or no due date |
| `RC-08` | Overdue actions escalated | Actions | High | an action more than 30 days overdue has not been escalated (record-check follow-ups excluded) |
| `RC-09` | Closed actions have closure evidence | Actions | Medium | a closed action has no closure evidence |
| `RC-10` | Due dates extended at most twice | Actions | Medium | an open action has more than 2 extensions and no forum-approved re-baseline |
| `RC-11` | KPIs submitted complete and on time | KPIs | Medium | a submitted KPI is missing, or arrived after the 4th business day, for one of the three most recent months whose submission window has closed (10 days after month end) |
| `RC-12` | Derived KPIs agree to source records | KPIs | High | a derived KPI in the pack differs from the value recomputed from the records (same three months as `RC-11`) |
| `RC-13` | Project actuals reconcile to the Finance ledger | Portfolio | High | reported actuals differ from the ledger by more than 5% |
| `RC-14` | Project status reports are current | Portfolio | Medium | an active project's latest status report is more than 35 days old, or missing |
| `RC-15` | Project RAG consistent with budget and schedule | Portfolio | Medium | a Green report is forecast more than 10% over budget or more than 30 days late |
| `RC-16` | Audit issues remediated by the agreed date | Audit | High | an open issue is past its effective due date |
| `RC-17` | Closed audit issues validated by Internal Audit | Audit | High | a closed issue has no Internal Audit validation |
| `RC-18` | Major ICT incidents reported on time | Resilience | High | an initial, intermediate or final report for a major incident (in the last 12 months) was late or is missing past its deadline |
| `RC-19` | Impact tolerance breaches have remediation actions | Resilience | High | a test that breached tolerance more than 10 days ago has no remediation action |
| `RC-20` | Critical ICT providers have a tested exit plan | Resilience | Medium | a provider supporting a critical or important function has no exit plan, an untested plan, or a test more than 12 months old |
| `RC-21` | Strategy reviewed and objectives delivered by projects | Strategy | Medium | a strategy is past its annual review, or an objective has no project delivering it |

**How a run works** (`run_record_checks`):

1. Each check returns the records it tested (by record id) and its exceptions. The result for each check (records tested, exceptions, pass rate and up to 300 exceptions as evidence) is stored against the run date.
2. Every new exception opens a **follow-up action** in the action log (source Record Check), due in 10 business days, with the check's severity as its priority. The owner is routed by area: the group's Technology Governance Analyst (forum secretary) for forum, action and KPI checks, except missing closure evidence, which goes back to the action's owner; the Finance partner for reconciliation breaks; the technology lead for project status and RAG checks; the issue owner for audit checks; the function owner for tolerance breaches; the Head of Operational Resilience for incident reporting and exit plans; the strategy or objective owner for strategy checks.
3. **De-duplication.** Each exception has a key: the record id, or the record id plus a fact (`record id|fact`). The fact is what would make it a new exception: a due date for audit issues and terms of reference, the extension count, the reporting period for project checks, the exit test date for providers. An exception is never followed up twice under the same key, even after a follow-up was closed as acknowledged. When the fact changes, the new key raises a new follow-up.
4. **Auto-closure.** An open follow-up whose record is still tested but no longer an exception under that key is closed automatically, with evidence that says the check passed on that date, or that the exception changed and was raised again.

`POST /api/tech/record-checks/run` runs every enabled check (as of today by default), replacing any results already stored for that date. The run is recorded in the audit trail.

## The 2026 replay: what is generated

`seed/techgov.py` builds the year on its own random stream, so the data governance history is unchanged by it, and the result is deterministic on SQLite and PostgreSQL.

1. **Reference data:** people, legal entities, forums and memberships, KPI definitions, record checks, strategies and objectives, critical or important functions, ICT providers and projects.
2. **Forum calendar:** 44 meetings with pack and minutes dates, attendance, quorum and agendas.
3. **Portfolio:** monthly Finance ledger postings from each project's start to October 2026 and monthly status reports for 2026, following one of six project profiles (green, amber, red, recovering, deteriorating, complete).
4. **Resilience:** 44 background incidents (never more than one threshold when critical services are affected, so they stay below the major line) plus 4 constructed major incidents; 24 scenario tests with 3 breaches and remediation actions for two of them.
5. **Audit issues** with their remediation actions, then **forum actions** raised at every held meeting, each with a dated lifecycle: extensions, closure and escalation when more than 30 days overdue.
6. **KPI values** for January to October 2026; derived KPIs are computed from the records at this point.
7. **Minutes and decisions** for every held meeting, written from the records as of the meeting date.
8. **Record-check replay:** a run at every month end from January to October and on 26 November 2026. Before each run the governance team works through the open follow-ups: each one raised more than 5 days earlier has an 80% chance of being worked, either by fixing the record (assign an owner, escalate, file evidence, record a re-baseline, restate a KPI, approve an extension, obtain Internal Audit validation, raise a remediation action, review terms of reference or a strategy) or by acknowledging a timing exception that cannot be undone (a late pack, late minutes, an inquorate meeting ratified later, low attendance, a reconciliation timing difference, a restated RAG, a late incident notification). Some cannot be closed yet (a project that has not reported, an exit test that is still planned, an objective with no project) and stay open until the record changes.

**Defects injected on purpose** so the checks have something real to find: late packs and late draft minutes (more often early in the year), minutes approved two meetings later, one inquorate meeting that still took decisions (Ireland Technology Forum, August), members with low attendance, actions without an owner or without closure evidence, actions extended three times, overdue actions not escalated, missing and late KPI submissions, three KPI transcription errors in packs, four reconciliation breaks, two projects reported Green while off track, a project that stopped reporting, audit issues past due without an approved extension, audit issues closed without validation, a late initial notification for a major incident, a tolerance breach without a remediation action, providers without a tested exit plan, an annual strategy review and a terms of reference review falling due, and an objective with no project delivering it. Some of these stay open at the snapshot date, as they would in practice.

Everything is synthetic: names, entities, providers, incidents, budgets, KPI series and audit findings are invented for the demonstration.

## Generated documents

`services/techgov_reports.py` builds the documents from the same records:

| Document | Endpoint |
|---|---|
| Meeting pack for any meeting (agenda with timings, minutes and action log, KPI scorecard, portfolio and Finance position, resilience and incidents, audit issues, items for decision) | `GET /api/tech/meetings/{id}/pack.html` |
| Minutes of a held meeting | `GET /api/tech/meetings/{id}/minutes.html` |
| Quarterly technology update for the board of the SE or the Irish entities | `GET /api/tech/reports/board-paper.html?group=SE\|IE` |
| Technology governance workbook (Excel) | `GET /api/tech/reports/governance-workbook.xlsx` |

Packs and papers are print-ready HTML. The static demo bundles every meeting pack, the minutes of every held meeting, both board papers and the workbook.

## API

All endpoints are under `/api/tech` and need a signed-in user. Writes need the admin or analyst role; auditors are read-only.

| Method | Path | What it does |
|---|---|---|
| GET | `/summary` | overview for the reporting date: KPI scorecards with trends, action log position, next meetings, portfolio, resilience, audit and record-check status |
| GET | `/entities` | legal entities with group, regulators, head of technology and forums |
| GET | `/forums` | forums with members, attendance rates, next meeting and open actions |
| GET | `/meetings` | every meeting with pack, minutes and quorum status |
| GET | `/meetings/{id}` | agenda with timings, attendance, minutes, decisions and actions raised |
| POST | `/meetings/{id}/issue-pack`, `/circulate-minutes`, `/approve-minutes` | meeting workflow (analyst or admin) |
| GET | `/meetings/{id}/pack.html`, `/meetings/{id}/minutes.html` | generated pack and minutes |
| GET | `/actions` | the action log with overdue and escalation flags and full history |
| POST | `/actions` | raise an action (analyst or admin) |
| PATCH | `/actions/{id}` | change status, owner or due date, add evidence, escalate or record a re-baseline (analyst or admin) |
| GET | `/kpis` | KPI definitions with monthly series for both groups |
| GET | `/strategy` | strategies and objectives with progress and linked projects |
| GET | `/projects` | portfolio with the latest status report, history and ledger reconciliation |
| GET | `/resilience` | functions, scenario tests, ICT incidents and the ICT third-party register |
| POST | `/dora/classify` | classify an incident with the DORA criteria (nothing stored) |
| GET | `/audit-issues` | audit and regulatory issues with their actions |
| GET | `/record-checks` | checks with latest results, evidence and history; run totals |
| POST | `/record-checks/run` | run the record checks now (analyst or admin) |
| GET | `/reports/board-paper.html`, `/reports/governance-workbook.xlsx` | board paper and workbook |

The counts behind the module are also in the public `GET /api/metrics`.

## Known limitations

- Business days ignore public holidays.
- The DORA model is simplified (see above) and is not a compliance tool.
- Submitted KPI values are synthetic series; in practice they would be fed from the systems of record.
- The reporting date follows the latest record-check run, so the seeded snapshot reads as of 26 November 2026 until the checks are run again.
- Packs are generated on demand from current records with a version label; there is no document repository or e-signature for approvals.
- The Finance ledger is a monthly actual per project in EUR; there are no accruals, currencies or cost centres beyond a reference.
- Record checks load the governance records into memory for each run, which is fine at this scale; at bank scale they would run in SQL.
