/**
 * Static live-demo backend. Reads the API snapshot exported by backend/app/scripts/export_demo.py
 * and handles write actions in memory (per browser tab). Access decisions use the TypeScript
 * mirror of the Python engine, parity-tested against the real engine.
 */
import type {
  AccessRequestRow, Asset, AuditEntry, AuditIssue, Employee, Forum, Gap, GovAction, MeetingDetail, MeetingRow, Policy, RecordChecksPayload,
  Rule, Severity, Stakeholder, Task, TechSummary,
} from "../types";
import { classifyResponse } from "./dora";
import { buildContext, evaluate, type ApprovalIn } from "./engine";

const BASE = `${import.meta.env.BASE_URL}demo/api/`;
const cache = new Map<string, Promise<any>>();
const state: Record<string, any> = {};

function file<T = any>(name: string): Promise<T> {
  if (state[name]) return Promise.resolve(state[name]);
  if (!cache.has(name)) {
    cache.set(name, fetch(`${BASE}${name}.json`).then((r) => {
      if (!r.ok) throw new Error(`Demo data missing: ${name}`);
      return r.json();
    }).then((d) => (state[name] = d)));
  }
  return cache.get(name)!;
}

const ROUTES: [RegExp, string][] = [
  [/^\/api\/metrics$/, "metrics"], [/^\/api\/dashboard\/summary$/, "dashboard"], [/^\/api\/jurisdictions$/, "jurisdictions"],
  [/^\/api\/requirements$/, "requirements"], [/^\/api\/transfers\/adequacy-matrix$/, "adequacy"], [/^\/api\/classifications$/, "classifications"],
  [/^\/api\/roles$/, "roles"], [/^\/api\/assets$/, "assets"], [/^\/api\/employees$/, "employees"], [/^\/api\/access-requests$/, "access-requests"],
  [/^\/api\/localisation\/records$/, "localisation-records"], [/^\/api\/localisation\/transfer-mechanisms$/, "transfer-mechanisms"],
  [/^\/api\/rules$/, "rules"], [/^\/api\/controls$/, "controls"], [/^\/api\/assessments$/, "assessments"], [/^\/api\/gaps$/, "gaps"],
  [/^\/api\/remediation-tasks$/, "remediation-tasks"], [/^\/api\/risk\/jurisdictions$/, "risk-latest"], [/^\/api\/risk\/history$/, "risk-history"],
  [/^\/api\/policies$/, "policies"], [/^\/api\/stakeholders$/, "stakeholders"], [/^\/api\/projects$/, "projects"],
  [/^\/api\/audit$/, "audit"], [/^\/api\/audit\/verify$/, "audit-verify"],
  // technology governance
  [/^\/api\/tech\/entities$/, "tech-entities"], [/^\/api\/tech\/forums$/, "tech-forums"], [/^\/api\/tech\/meetings$/, "tech-meetings"],
  [/^\/api\/tech\/actions$/, "tech-actions"], [/^\/api\/tech\/kpis$/, "tech-kpis"], [/^\/api\/tech\/strategy$/, "tech-strategy"],
  [/^\/api\/tech\/projects$/, "tech-projects"], [/^\/api\/tech\/resilience$/, "tech-resilience"],
  [/^\/api\/tech\/audit-issues$/, "tech-audit-issues"], [/^\/api\/tech\/record-checks$/, "tech-record-checks"],
];

class DemoError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

const SLA: Record<Severity, number> = { Critical: 7, High: 30, Medium: 60, Low: 90 };
const today = () => new Date().toISOString().slice(0, 10);
const nowIso = () => new Date().toISOString().slice(0, 19);
const addDays = (d: string, n: number) => new Date(Date.parse(d + "T00:00:00Z") + n * 86400000).toISOString().slice(0, 10);
const matrix = (impact: number, likelihood: number): Severity => {
  const s = impact * likelihood;
  return s >= 12 ? "Critical" : s >= 8 ? "High" : s >= 4 ? "Medium" : "Low";
};
const RANK: Record<string, number> = { Low: 1, Medium: 2, High: 3, Critical: 4 };

async function audit(actor: string, action: string, entity_type: string, entity_id: string, details: Record<string, any>, jurisdiction: string | null) {
  const log: AuditEntry[] = await file("audit");
  const id = (log[0]?.id ?? 0) + 1;
  log.unshift({ id, timestamp: nowIso(), actor, action, entity_type, entity_id, jurisdiction, details,
    hash: "demo-session (not persisted)", prev_hash: log[0]?.hash ?? "" });
}

function ownerFor(fn: string, j: string, asset: Asset | null, people: Stakeholder[]): Stakeholder | undefined {
  if (fn === "DPO") return people.find((s) => s.function === "DPO" && s.jurisdiction === j);
  if (fn === "Data Steward") return people.find((s) => s.function === "Data Steward" && s.jurisdiction === j);
  if (fn === "Data Owner") return people.find((s) => s.id === asset?.owner_id) ?? people.find((s) => s.function === "Data Owner" && s.domain === asset?.domain);
  if (fn === "IAM") return people.find((s) => s.function === "IAM");
  if (fn === "Control Owner") return people.find((s) => s.title.startsWith("Chief Information Security"));
  return people.find((s) => s.title.startsWith("Chief Data"));
}

async function evaluateRequest(body: any, user: string): Promise<AccessRequestRow> {
  const [employees, assets, roles, requirements, jurisdictions, adequacy, mechanisms, rules, people, requests] = await Promise.all([
    file<Employee[]>("employees"), file<Asset[]>("assets"), file("roles"), file("requirements"), file("jurisdictions"), file("adequacy"),
    file("transfer-mechanisms"), file<Rule[]>("rules"), file<Stakeholder[]>("stakeholders"), file<AccessRequestRow[]>("access-requests"),
  ]);
  const emp = employees.find((e) => e.id === Number(body.employee_id));
  const asset = assets.find((a) => a.id === Number(body.asset_id));
  if (!emp || !asset) throw new DemoError(404, "Unknown employee or asset");
  const asOf = today();
  const approvals: ApprovalIn[] = (body.approvals ?? []).map((a: any) => ({ approval_type: a.approval_type, status: a.status ?? "Approved", decided_at: a.decided_at ?? asOf }));
  const ctx = buildContext({ roles, requirements, jurisdictions, adequacy, mechanisms, rules }, emp, asset,
    { access_type: body.access_type, purpose: body.purpose, ticket_ref: body.ticket_ref }, approvals, asOf);
  const trace = evaluate(ctx, rules);
  const id = Math.max(...requests.map((r) => r.id)) + 1;
  const ref = `AR-${asOf.slice(0, 4)}-D${String(id).padStart(4, "0")}`;

  // steps 7-9: gaps for failed detective controls, routed and given an SLA
  const gaps: Gap[] = await file("gaps");
  const ruleMeta = new Map(rules.map((r) => [r.code, r]));
  const created: string[] = [];
  for (const r of trace.rules.filter((x) => !x.passed && x.raises_gap)) {
    const meta = ruleMeta.get(r.code)!;
    const severity = matrix(trace.effective_classification, RANK[r.severity]);
    const gapJ = r.code === "ACC-003" || r.code === "ACC-004" ? emp.jurisdiction : asset.jurisdiction;
    const owner = ownerFor(meta.owner_function, gapJ, asset, people);
    const gid = Math.max(...gaps.map((g) => g.id)) + 1;
    const gref = `GAP-D${String(gid).padStart(4, "0")}`;
    const due = addDays(asOf, SLA[severity]);
    const task: Task = { id: gid * 10, task_ref: `RT-D${gid}`, gap_id: gid, gap_ref: gref, title: `Remediate: ${r.code} ${r.name}`,
      action: meta.remediation, owner: owner?.name ?? null, owner_id: owner?.id ?? null, priority: severity, status: "Not Started",
      due_date: due, created_at: nowIso(), completed_at: null, jurisdiction: gapJ };
    gaps.unshift({ id: gid, gap_ref: gref, source: "access_check", rule_code: r.code, control_code: null, assessment_id: null,
      access_request_id: id, jurisdiction: gapJ, title: `${r.code} ${r.name}`, description: r.message, impact: trace.effective_classification,
      likelihood: RANK[r.severity], severity, status: "Open", owner: owner?.name ?? null, owner_id: owner?.id ?? null,
      owner_title: owner?.title ?? null, occurrences: 1, identified_at: nowIso(), last_seen_at: nowIso(), due_date: due,
      resolved_at: null, resolution_note: null, overdue: false, tasks: [task] });
    (await file<Task[]>("remediation-tasks")).unshift(task);
    created.push(gref);
    await audit("control-engine", "GAP_CREATED", "ComplianceGap", gref, { severity, rule: r.code, owner: owner?.name, due }, gapJ);
  }
  if (created.length) trace.gaps = created;
  const row: AccessRequestRow = {
    id, request_ref: ref, employee_id: emp.id, employee_ref: emp.employee_ref, employee_name: emp.full_name, employee_jurisdiction: emp.jurisdiction,
    asset_id: asset.id, asset_ref: asset.asset_ref, asset_name: asset.name, asset_jurisdiction: asset.jurisdiction, access_type: body.access_type,
    purpose: body.purpose, ticket_ref: body.ticket_ref ?? null, requested_at: nowIso(), decision: trace.decision, decision_reason: trace.reason,
    risk_score: trace.risk_score, risk_rating: trace.risk_rating, cross_border: trace.cross_border, legacy: false,
    granted_until: null, revoked_at: null,
  };
  requests.unshift(row);
  const details = await file("access-request-details");
  const full = { ...row, trace, justification: body.justification ?? "", approvals: approvals.map((a) => ({ type: a.approval_type, status: a.status ?? "Approved", decided_at: a.decided_at, approver: null })) };
  details[id] = full;
  await audit(user, "ACCESS_REQUEST_EVALUATED", "AccessRequest", ref, { employee: emp.employee_ref, asset: asset.asset_ref, decision: trace.decision,
    failed_rules: trace.rules.filter((r) => !r.passed).map((r) => r.code) }, asset.jurisdiction);
  return full;
}

function requireWriter(role?: string) {
  if (role === "auditor") throw new DemoError(403, "Requires role: admin, analyst");
}

// ------------------------------------------------------------------ technology governance (in-memory, per tab)
const ESCALATION_ROUTES: Record<string, string> = { "Audit|SE": "SE-MB", "Audit|IE": "IE-BAC", "Resilience|SE": "SE-ORC", "Resilience|IE": "IE-BRC" };
const TECH_FORUM: Record<string, string> = { SE: "SE-TF", IE: "IE-TF" };
const daysBetween = (a: string, b: string) => Math.round((Date.parse(b + "T00:00:00Z") - Date.parse(a + "T00:00:00Z")) / 86400000);

async function reportingDate(): Promise<string> {
  return (await file<TechSummary>("tech-summary")).reporting_date;
}
/** Writes are stamped like the API: the later of today and the reporting date. */
async function stamp(): Promise<string> {
  const r = await reportingDate();
  return today() > r ? today() : r;
}

function refreshState(a: GovAction, asOf: string) {
  const open = a.status !== "Closed";
  const days = open && a.due_date && a.due_date < asOf ? daysBetween(a.due_date, asOf) : 0;
  a.overdue = days > 0;
  a.days_overdue = days;
  a.escalation_due = days > 30 && !a.escalated_at && a.source !== "Record Check";
}

async function escalationCode(a: GovAction): Promise<string> {
  if (a.meeting_id) {
    const m = (await file<MeetingRow[]>("tech-meetings")).find((x) => x.id === a.meeting_id);
    const f = (await file<Forum[]>("tech-forums")).find((x) => x.code === m?.forum_code);
    if (f) return f.parent_forum ?? f.code;
  }
  return ESCALATION_ROUTES[`${a.source}|${a.governance_group}`] ?? TECH_FORUM[a.governance_group] ?? "SE-TF";
}

/** Copy an updated action into every cached payload that shows it (list, meeting detail, audit issue). */
async function syncAction(a: GovAction) {
  const list = await file<GovAction[]>("tech-actions");
  const i = list.findIndex((x) => x.id === a.id);
  if (i >= 0) list[i] = a; else list.unshift(a);
  if (a.meeting_id) {
    const d = (await file<Record<string, MeetingDetail>>("tech-meeting-details"))[a.meeting_id];
    if (d) {
      const j = d.actions.findIndex((x) => x.id === a.id);
      if (j >= 0) d.actions[j] = { ...a }; else d.actions.push({ ...a });
      d.actions_raised = d.actions.length;
    }
  }
  if (a.audit_issue_ref) {
    const iss = (await file<AuditIssue[]>("tech-audit-issues")).find((x) => x.issue_ref === a.audit_issue_ref);
    const row = iss?.actions.find((x) => x.action_ref === a.action_ref);
    if (row) Object.assign(row, { status: a.status, due_date: a.due_date, overdue: a.overdue, owner: a.owner });
  }
}

async function patchAction(id: number, body: any, user: string): Promise<GovAction> {
  const list = await file<GovAction[]>("tech-actions");
  const current = list.find((x) => x.id === id);
  if (!current) throw new DemoError(404, "Unknown action");
  const a: GovAction = structuredClone(current);  // validate on a copy, like the API's rollback on error
  const at = await stamp();
  const reason = String(body.reason ?? "").trim();
  const hist = [...a.history];
  if (body.owner_id !== undefined && body.owner_id !== null && Number(body.owner_id) !== a.owner_id) {
    const p = (await file<Stakeholder[]>("stakeholders")).find((x) => x.id === Number(body.owner_id));
    if (!p) throw new DemoError(422, "Unknown owner");
    hist.push({ date: at, change: "owner", from: a.owner_id, to: p.id, by: user, reason });
    Object.assign(a, { owner_id: p.id, owner: p.name, owner_title: p.title });
  }
  if (body.due_date && body.due_date !== a.due_date) {
    if (!reason) throw new DemoError(422, "A reason is required to change a due date");
    if (String(body.due_date) < at.slice(0, 10)) throw new DemoError(422, "A new due date cannot be in the past");
    hist.push({ date: at, change: "due_date", from: a.due_date, to: body.due_date, by: user, reason });
    if (a.original_due_date === null) a.original_due_date = body.due_date;
    else if (a.due_date === null || String(body.due_date) > a.due_date) a.extension_count += 1;
    a.due_date = body.due_date;
  }
  if (body.rebaseline) {
    if (!reason) throw new DemoError(422, "Record the forum decision that approved the re-baseline");
    hist.push({ date: at, change: "rebaseline", by: user, reason });
  }
  if (body.escalate) {
    if (a.status === "Closed") throw new DemoError(422, "A closed action cannot be escalated");
    if (a.escalated_at) throw new DemoError(422, "The action has already been escalated");
    const code = await escalationCode(a);
    a.escalated_to = code;
    a.escalated_at = at;
    hist.push({ date: at, change: "escalated", to: code, by: user, reason: reason || "Overdue action escalated" });
  }
  if (body.status && body.status !== a.status) {
    if (body.status === "Closed") {
      const evidence = String(body.closure_evidence !== undefined ? body.closure_evidence : (a.closure_evidence ?? "")).trim();
      if (!evidence) throw new DemoError(422, "Closure evidence is required to close an action");
      a.closure_evidence = evidence;
      a.closed_at = at;
    } else if (a.status === "Closed") {
      if (!reason) throw new DemoError(422, "A reason is required to reopen a closed action");
      a.closed_at = null;
      if (a.closure_evidence) hist.push({ date: at, change: "evidence", by: user, reason: `Evidence withdrawn on reopening: ${a.closure_evidence}` });
      a.closure_evidence = null;
    }
    hist.push({ date: at, change: "status", from: a.status, to: body.status, by: user, reason });
    a.status = body.status;
  } else if (String(body.closure_evidence ?? "").trim()) {
    a.closure_evidence = String(body.closure_evidence).trim();
    hist.push({ date: at, change: "evidence", by: user, reason: reason || "Closure evidence added" });
  }
  a.history = hist;
  refreshState(a, await reportingDate());
  await syncAction(a);
  await audit(user, "GOVERNANCE_ACTION_UPDATED", "GovernanceAction", a.action_ref, body, null);
  return a;
}

async function createAction(body: any, user: string): Promise<GovAction> {
  const errors: string[] = [];
  if (!["SE", "IE"].includes(body.governance_group)) errors.push("governance_group must be SE or IE");
  const title = String(body.title ?? "").trim();
  if (title.length < 5 || title.length > 220) errors.push("Title must be 5 to 220 characters");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(body.due_date ?? ""))) errors.push("A due date is required");
  if (body.priority && !["Critical", "High", "Medium", "Low"].includes(body.priority)) errors.push("Unknown priority");
  if (body.source && !["Forum", "Audit", "Resilience", "Strategy"].includes(body.source)) errors.push("Unknown source");
  if (errors.length) throw new DemoError(422, errors.join("; "));
  const owner = (await file<Stakeholder[]>("stakeholders")).find((x) => x.id === Number(body.owner_id));
  if (!owner) throw new DemoError(422, "Unknown owner");
  let meeting: MeetingRow | undefined;
  if (body.meeting_id) {
    meeting = (await file<MeetingRow[]>("tech-meetings")).find((x) => x.id === Number(body.meeting_id));
    if (!meeting) throw new DemoError(422, "Unknown meeting");
  }
  const list = await file<GovAction[]>("tech-actions");
  const at = await stamp();
  const a: GovAction = {
    id: Math.max(0, ...list.map((x) => x.id)) + 1, action_ref: `GA-${at.slice(0, 4)}-${String(list.length + 1).padStart(4, "0")}`,
    source: body.source ?? "Forum", governance_group: body.governance_group, legal_entity: null, title, description: body.description ?? "",
    owner_id: owner.id, owner: owner.name, owner_title: owner.title, priority: body.priority ?? "Medium", raised_at: at,
    original_due_date: body.due_date, due_date: body.due_date, status: "Open", closed_at: null, closure_evidence: null, extension_count: 0,
    escalated_to: null, escalated_at: null, overdue: false, days_overdue: 0, escalation_due: false, meeting_id: meeting?.id ?? null,
    meeting_ref: meeting?.meeting_ref ?? null, audit_issue_ref: null, resilience_test_ref: null, record_check_code: null,
    history: [{ date: at, change: "created", by: user, reason: "Raised in the platform (demo session)" }],
  };
  refreshState(a, await reportingDate());
  await syncAction(a);
  await audit(user, "GOVERNANCE_ACTION_CREATED", "GovernanceAction", a.action_ref, { owner_id: a.owner_id, due: a.due_date }, null);
  return a;
}

async function meetingStep(id: number, step: string, user: string): Promise<MeetingDetail> {
  const details = await file<Record<string, MeetingDetail>>("tech-meeting-details");
  const d = details[id];
  if (!d) throw new DemoError(404, "Unknown meeting");
  const at = await stamp();
  if (step === "issue-pack") {
    if (!["Scheduled", "Pack Issued"].includes(d.status)) throw new DemoError(409, "The meeting has already been held");
    d.pack_version = !d.pack_issued_at ? "v1.0" : `v1.${Number((d.pack_version ?? "v1.0").split(".").at(-1)) + 1}`;
    d.pack_issued_at = at;
    d.status = "Pack Issued";
    d.pack_late_days = businessDaysLate(d.pack_due_date, at);
  } else if (step === "circulate-minutes") {
    if (d.status !== "Held") throw new DemoError(409, "Minutes can only be circulated for a held meeting awaiting approval");
    d.minutes_circulated_at = at;
  } else {
    if (d.status !== "Held" || !d.minutes_circulated_at) throw new DemoError(409, "Minutes must be circulated before they can be approved");
    d.minutes_approved_at = at;
    d.status = "Minutes Approved";
  }
  const pick = ({ status, pack_issued_at, pack_version, pack_late_days, minutes_circulated_at, minutes_approved_at }: MeetingDetail) =>
    ({ status, pack_issued_at, pack_version, pack_late_days, minutes_circulated_at, minutes_approved_at });
  const row = (await file<MeetingRow[]>("tech-meetings")).find((x) => x.id === d.id);
  if (row) Object.assign(row, pick(d));
  const next = (await file<TechSummary>("tech-summary")).next_meetings.find((x) => x.id === d.id);
  if (next) Object.assign(next, pick(d));
  const action = { "issue-pack": "MEETING_PACK_ISSUED", "circulate-minutes": "MINUTES_CIRCULATED", "approve-minutes": "MINUTES_APPROVED" }[step]!;
  await audit(user, action, "ForumMeeting", d.meeting_ref, {}, null);
  return d;
}

/** The overview recounts the action log so demo-session changes show up there too. */
async function techSummary(): Promise<TechSummary> {
  const sum = await file<TechSummary>("tech-summary");
  const acts = await file<GovAction[]>("tech-actions");
  const asOf = sum.reporting_date;
  const open = acts.filter((a) => a.status !== "Closed");
  const since = new Date(Date.parse(asOf + "T00:00:00Z") - 30 * 86400000).toISOString().slice(0, 10);
  const bySource: Record<string, number> = { Forum: 0, Audit: 0, Resilience: 0, "Record Check": 0, Strategy: 0 };
  open.forEach((a) => (bySource[a.source] = (bySource[a.source] ?? 0) + 1));
  sum.actions = {
    ...sum.actions, open: open.length, overdue: open.filter((a) => a.overdue).length, escalation_due: open.filter((a) => a.escalation_due).length,
    escalated_open: open.filter((a) => a.escalated_at).length, total: acts.length,
    closed_30d: acts.filter((a) => a.closed_at && a.closed_at > since && a.closed_at <= (today() > asOf ? today() : asOf)).length,
    by_source: bySource,
    by_group: { SE: { open: open.filter((a) => a.governance_group === "SE").length, overdue: open.filter((a) => a.governance_group === "SE" && a.overdue).length },
      IE: { open: open.filter((a) => a.governance_group === "IE").length, overdue: open.filter((a) => a.governance_group === "IE" && a.overdue).length } },
  };
  sum.record_checks.open_follow_ups = open.filter((a) => a.source === "Record Check").length;
  return sum;
}

async function techWrite(method: string, path: string, body: any, user: string): Promise<unknown | undefined> {
  if (method === "POST" && path === "/api/tech/actions") return createAction(body ?? {}, user);
  let m = path.match(/^\/api\/tech\/actions\/(\d+)$/);
  if (method === "PATCH" && m) return patchAction(Number(m[1]), body ?? {}, user);
  m = path.match(/^\/api\/tech\/meetings\/(\d+)\/(issue-pack|circulate-minutes|approve-minutes)$/);
  if (method === "POST" && m) return meetingStep(Number(m[1]), m[2], user);
  if (method === "POST" && path === "/api/tech/record-checks/run") {
    const rc = await file<RecordChecksPayload>("tech-record-checks");
    const last = rc.runs.at(-1)!;
    return { as_of: last.as_of, checks: rc.checks.length, records_tested: last.population, exceptions: last.exceptions,
      follow_ups_created: 0, pass_rate: last.pass_rate, demo: true };
  }
  return undefined;
}

function businessDaysLate(due: string, issued: string): number {
  // business days from the due date to the issue date (weekends excluded), 0 when on time
  let d = new Date(due.slice(0, 10) + "T00:00:00Z");
  const end = new Date(issued.slice(0, 10) + "T00:00:00Z");
  let n = 0;
  while (d < end) {
    d = new Date(d.getTime() + 86400000);
    const wd = d.getUTCDay();
    if (wd !== 0 && wd !== 6) n++;
  }
  return n;
}

export async function demoRequest<T>(method: string, rawPath: string, body: any, session: { role: string; username: string } | null): Promise<T> {
  const path = rawPath.split("?")[0];
  const user = session?.username ?? "demo";
  if (method === "GET") {
    if (path === "/api/tech/summary") return (await techSummary()) as T;
    const hit = ROUTES.find(([re]) => re.test(path));
    if (hit) return file(hit[1]);
    const tm = path.match(/^\/api\/tech\/meetings\/(\d+)$/);
    if (tm) {
      const d = (await file<Record<string, MeetingDetail>>("tech-meeting-details"))[tm[1]];
      if (!d) throw new DemoError(404, "Unknown meeting");
      return d as T;
    }
    let m = path.match(/^\/api\/access-requests\/(\d+)$/);
    if (m) return (await file("access-request-details"))[m[1]];
    m = path.match(/^\/api\/assessments\/(\d+)$/);
    if (m) {
      const a = (await file("assessments")).find((x: any) => x.id === Number(m![1]));
      return { ...a, evidence: (await file("assessment-evidence"))[m[1]] ?? [] } as T;
    }
    m = path.match(/^\/api\/jurisdictions\/([A-Z]{2})$/i);
    if (m) return (await file("jurisdictions")).find((j: any) => j.code === m![1].toUpperCase());
    throw new DemoError(404, `Not available in demo: ${path}`);
  }

  if (method === "POST" && path === "/api/tech/dora/classify") {  // pure calculation: any signed-in role, like the API
    const { detected_at, classified_at, ...facts } = body ?? {};
    return { ...classifyResponse(facts, detected_at, classified_at), demo: true } as T;
  }
  requireWriter(session?.role);
  if (method === "POST" && path === "/api/access-requests/evaluate") return (await evaluateRequest(body, user)) as T;
  if (path.startsWith("/api/tech/")) {
    const r = await techWrite(method, path, body, user);
    if (r !== undefined) return r as T;
  }

  let m = path.match(/^\/api\/rules\/([A-Z0-9-]+)$/);
  if (method === "PATCH" && m) {
    if (session?.role !== "admin") throw new DemoError(403, "Requires role: admin");
    const rule = (await file<Rule[]>("rules")).find((r) => r.code === m![1]);
    if (!rule) throw new DemoError(404, "Unknown rule");
    Object.assign(rule, body);
    await audit(user, "RULE_RECONFIGURED", "GovernanceRule", rule.code, { after: body }, null);
    return rule as T;
  }
  m = path.match(/^\/api\/gaps\/(\d+)(\/remediate)?$/);
  if (m) {
    const gaps: Gap[] = await file("gaps");
    const g = gaps.find((x) => x.id === Number(m![1]));
    if (!g) throw new DemoError(404, "Not found");
    const close = (status: string, note: string) => {
      g.status = status; g.resolved_at = nowIso(); g.resolution_note = note; g.overdue = false;
      g.tasks.forEach((t) => { t.status = "Completed"; t.completed_at = nowIso(); });
    };
    if (m[2]) close("Resolved", `Corrective action completed by ${user} (demo session; retest on next cycle).`);
    else if (body.status === "Resolved" || body.status === "Risk Accepted") close(body.status, body.note ?? `${body.status} by ${user}`);
    else if (body.status) g.status = body.status;
    await audit(user, m[2] ? "GAP_RESOLVED" : "GAP_STATUS_CHANGED", "ComplianceGap", g.gap_ref, { status: g.status }, g.jurisdiction);
    return g as T;
  }
  m = path.match(/^\/api\/remediation-tasks\/(\d+)$/);
  if (method === "PATCH" && m) {
    const t = (await file<Task[]>("remediation-tasks")).find((x) => x.id === Number(m![1]));
    if (!t) throw new DemoError(404, "Not found");
    Object.assign(t, body);
    if (body.status === "Completed") t.completed_at = nowIso();
    await audit(user, "TASK_UPDATED", "RemediationTask", t.task_ref, body, t.jurisdiction);
    return t as T;
  }
  if (method === "POST" && path === "/api/assessments/run") {
    const latest = (await file("assessments")).filter((a: any) => a.cycle === "2026-Q4");
    const results: Record<string, number> = {};
    latest.forEach((a: any) => (results[a.result] = (results[a.result] ?? 0) + 1));
    return { as_of: "2026-11-26", assessments: latest.length, results, demo: true } as T;
  }
  m = path.match(/^\/api\/policies\/(\d+)\/versions(?:\/(\d+)\/approve)?$/);
  if (method === "POST" && m) {
    const p = (await file<Policy[]>("policies")).find((x) => x.id === Number(m![1]));
    if (!p) throw new DemoError(404, "Not found");
    if (!m[2]) {
      if (p.versions.some((v) => v.status === "In Review")) throw new DemoError(409, "A draft is already in progress for this policy");
      const [maj, min] = p.current_version.split(".").map(Number);
      const version = body.major ? `${maj + 1}.0` : `${maj}.${min + 1}`;
      p.versions.push({ id: Date.now(), version, status: "In Review", change_summary: body.change_summary, content: body.content,
        author: session?.username === "admin" ? "Governance Administrator" : "Governance Analyst", approved_by: null, approved_at: null, effective_date: null, created_at: nowIso() });
      await audit(user, "POLICY_VERSION_DRAFTED", "Policy", `${p.code} v${version}`, { change_summary: body.change_summary }, null);
    } else {
      if (session?.role !== "admin") throw new DemoError(403, "Requires role: admin");
      const v = p.versions.find((x) => x.id === Number(m![2]));
      if (!v || v.status !== "In Review") throw new DemoError(409, "Only versions in review can be approved");
      if (v.author === "Governance Administrator") throw new DemoError(403, "Maker-checker: the author cannot approve their own version");
      p.versions.forEach((x) => { if (x.status === "Published") x.status = "Superseded"; });
      Object.assign(v, { status: "Published", approved_by: "Governance Administrator", approved_at: nowIso(), effective_date: today() });
      p.current_version = v.version; p.last_reviewed = today(); p.next_review_date = addDays(today(), 30 * p.review_cycle_months); p.review_overdue = false;
      await audit(user, "POLICY_VERSION_PUBLISHED", "Policy", `${p.code} v${v.version}`, {}, null);
    }
    p.version_count = p.versions.length;
    return p as T;
  }
  throw new DemoError(501, "This action needs the full-stack deployment (Docker). The live demo runs on a static snapshot.");
}
