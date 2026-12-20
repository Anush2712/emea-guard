# 5-minute walkthroughs

Use the live demo (https://anush2712.github.io/emea-guard/) or `docker compose up` (http://localhost:8080). Create an account (the first account on a fresh database is the admin). There are two tours: data governance, then technology governance.

## Data governance tour

1. **Dashboard.** Residual risk per jurisdiction, coloured and labelled on the 4-level scale. Use the trend selector to highlight one jurisdiction against the others. Point out the priority gaps: each has an owner and an SLA date.
2. **Access control → "JD scenario: Germany employee → Irish customer data" → Evaluate.** Walk the 10-step pipeline and the 20-rule table. Untick *Data owner* and re-evaluate: the decision becomes *Pending approval* (escalate rule `APR-002`).
3. **"UK employee → Swiss client identifying data".** Denied by residency (`LOC-001`) and banking secrecy (`LOC-003`). Those are preventive controls doing their job, so they raise no gap themselves. The gap you do see comes from an unrelated weakness the same check surfaced on that asset (`DAT-004`: records held past their retention period), which shows how one access check doubles as a detective control on the data.
4. **"South Africa hub → German personal data".** Denied by `LOC-002` because the DE→ZA SCC expired, and a compliance gap is raised and routed to the German DPO with a deadline. That is the difference between a control working and a control being broken.
5. **Data localisation → Adequacy matrix.** Which flows are adequate, covered by a mechanism, or exposed.
6. **Control assessments.** 16 automated tests × 10 jurisdictions per cycle. Click a red cell to see the exact exceptions (evidence). Show the Governance rules tab: an admin can switch a rule off or change its severity at runtime.
7. **Gaps & remediation.** Open a control gap, *Apply corrective action & resolve*, then *Run control tests now*: the control passes on retest (in the full stack, gaps auto-close on retest).
8. **Risk & reports.** Driver decomposition per jurisdiction; download the Excel risk report (10 sheets built with Pandas) and the Plotly executive report.
9. **Policies.** Draft a new version as one user; an admin who isn't the author approves it (maker-checker).
10. **Audit trail → Verify chain integrity.** Every action above is in the hash-chained log.

### Talking points

- **Pure engine, thin services.** `engine/access.py` has no database or I/O, so it is unit-tested directly and mirrored in TypeScript for the static demo, with a parity test in CI.
- **Configurable, not hard-coded.** Rules live in YAML and in a database table that admins can change at runtime; every change is audited.
- **Preventive vs detective.** Denials are logged; only failures that reveal a broken control become gaps, which keeps the gap register meaningful.
- **Generated history.** The seed replays a year through the real engines, so the trends and gap lifecycle are the system's own output.
- **Tamper evidence.** The audit log is a hash chain; tests prove that editing a past row is detected.

## Technology governance tour

The technology governance pages sit in their own group in the menu. Everything is fictional: "EMEA Guard Bank SE" (an EU Societas Europaea with branches) and its Irish entities, reported as of 26 November 2026.

1. **Overview.** The key performance indicator (KPI) scorecards for the SE and Ireland for October 2026, each KPI with its Red, Amber or Green status and trend; the next forum meetings and their pack due dates; open and overdue actions; the portfolio position against budget; major incidents; open audit issues; and the record-check pass rate over the year.
2. **Forums and meetings → Ireland Technology Forum, August 2026.** Attendance shows the meeting was not quorate, yet the minutes record decisions. That is exactly what record check `RC-04` flagged at the August month-end run, and the follow-up says the decisions were ratified at the next quorate meeting. Open the meeting pack and the minutes: both are generated from the records, and the minutes quote the action log, KPI and portfolio position as of the meeting date.
3. **Action log.** Filter to overdue or escalated actions. The resilience action to remove a single point of failure in the mobile banking identity flow was extended once with a reason ("Vendor dependency") and, once more than 30 days overdue, escalated to the Board Risk Committee. Open any action to see its dated history. Try to close an action without closure evidence: the platform refuses.
4. **Strategy and portfolio.** The Dublin data centre exit reports actuals about 12% above the Finance ledger for October (a reconciliation break, record check `RC-13`), and the mobile banking re-platform reports Green while forecast 13% over budget and 40 days late (`RC-15`). On the strategy side, the SE objective to register and risk-assess every artificial intelligence (AI) use case has no project delivering it (`RC-21`).
5. **Operational resilience.** The July outage of online and mobile banking is a major incident under the DORA (Digital Operational Resilience Act) criteria: critical services affected, more than 100,000 clients, reputational impact and more than 2 hours of downtime. Its initial notification went 1.5 hours past the deadline. In the classifier, enter a critical service with 3 hours of downtime in two Member States: major, with the initial, intermediate and final report deadlines. Untick "critical services affected": not major, unless there was a malicious unauthorised access, which counts as affecting critical services on its own. In the third-party register, the backup provider has no exit plan and the Irish core banking software provider was last tested over a year ago.
6. **Record checks.** 21 checks with their latest results and evidence, and the monthly trend. Open a check with exceptions to see each record, why it failed and the follow-up action it opened.
7. **Reports.** Download the board paper for either group and the Excel governance workbook.

### Talking points

- **One set of records.** Packs, minutes, KPIs, board papers and the checks all read the same tables, so they cannot disagree with each other without a record check noticing.
- **Records you can look back on.** Every action change is dated, so the platform rebuilds the action log as it stood on any past date; that is how minutes and month-end checks show the position at the time.
- **Discrepancies become actions.** An exception opens a follow-up routed to the right owner with a due date; it is not raised twice for the same issue and closes itself when the record is fixed.
- **DORA as a pure engine.** `engine/dora.py` has no database or I/O, so it is unit-tested and mirrored in TypeScript for the static demo, with a parity test in CI.
