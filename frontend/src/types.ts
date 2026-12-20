export type Severity = "Critical" | "High" | "Medium" | "Low";
export const SEVERITIES: Severity[] = ["Critical", "High", "Medium", "Low"];
export type Decision = "APPROVED" | "APPROVED_WITH_FINDINGS" | "PENDING_APPROVAL" | "DENIED";

export interface Jurisdiction {
  id: number; code: string; name: string; region: string; is_eu: boolean; is_eea: boolean; eu_adequacy: boolean;
  data_protection_authority: string; financial_regulator: string; primary_law: string; residency_regime: string;
  banking_secrecy: boolean; breach_notification_hours: number; inherent_risk: number; status: string;
  national_requirements?: number; data_assets?: number; employees?: number;
}
export interface Requirement {
  id: number; code: string; scope: "GLOBAL" | "EU" | "NATIONAL"; jurisdiction: string | null; regime: string;
  reference: string; title: string; description: string; category: string; min_classification: number;
}
export interface Permission { domain: string; max_classification: number; access_types: string[] }
export interface Role { id: number; name: string; description: string; privileged: boolean; permissions: Permission[] }
export interface Location { id: number; jurisdiction: string; type: string; hosting_region: string }
export interface Asset {
  id: number; asset_ref: string; name: string; domain: string; system: string; hosting_provider: string;
  is_third_party_hosted: boolean; processor_agreement_ref: string | null; jurisdiction: string;
  classification_level: number | null; classification: string; owner_id: number | null; owner: string | null;
  contains_personal_data: boolean; contains_special_category: boolean; contains_cid: boolean; residency_required: boolean;
  encrypted_at_rest: boolean; dpia_completed: boolean; ropa_registered: boolean; retention_days: number;
  oldest_record_date: string; record_count: number; allowed_purposes: string[]; locations: Location[];
}
export interface Employee {
  id: number; employee_ref: string; full_name: string; email: string; jurisdiction: string; business_unit: string;
  role: string; role_privileged: boolean; status: string; hire_date: string; termination_date: string | null;
  last_training_date: string | null; last_access_review: string | null;
}
export interface Rule {
  code: string; name: string; category: string; severity: Severity; effect: "deny" | "escalate" | "flag";
  raises_gap: boolean; enabled: boolean; params: Record<string, any>; requirement_codes: string[];
  remediation: string; owner_function: string; description: string;
}
export interface RuleResult {
  code: string; name: string; category: string; severity: Severity; effect: string; raises_gap: boolean;
  passed: boolean; applicable: boolean; message: string; requirement_codes: string[];
}
export interface Trace {
  decision: Decision; reason: string; risk_score: number; risk_rating: Severity; cross_border: boolean;
  effective_classification: number; steps: { step: number; name: string; detail: string }[]; rules: RuleResult[]; gaps?: string[];
}
export interface AccessRequestRow {
  id: number; request_ref: string; employee_id: number; employee_ref: string; employee_name: string; employee_jurisdiction: string;
  asset_id: number; asset_ref: string; asset_name: string; asset_jurisdiction: string; access_type: string; purpose: string;
  ticket_ref: string | null; requested_at: string; decision: Decision; decision_reason: string; risk_score: number;
  risk_rating: Severity; cross_border: boolean; legacy: boolean; granted_until: string | null; revoked_at: string | null;
  trace?: Trace; approvals?: { type: string; status: string; decided_at: string; approver: string | null }[]; justification?: string;
}
export interface TransferMechanism {
  id: number; source: string; destination: string; mechanism: string; reference: string; valid_from: string;
  valid_until: string; tia_completed: boolean; status: string;
}
export interface Task {
  id: number; task_ref: string; gap_id: number; gap_ref: string; title: string; action: string; owner: string | null;
  owner_id: number | null; priority: Severity; status: string; due_date: string; created_at: string; completed_at: string | null; jurisdiction: string;
}
export interface Gap {
  id: number; gap_ref: string; source: string; rule_code: string | null; control_code: string | null; assessment_id: number | null;
  access_request_id: number | null; jurisdiction: string; title: string; description: string; impact: number; likelihood: number;
  severity: Severity; status: string; owner: string | null; owner_id: number | null; owner_title: string | null; occurrences: number;
  identified_at: string; last_seen_at: string; due_date: string; resolved_at: string | null; resolution_note: string | null;
  overdue: boolean; tasks: Task[];
}
export interface Control {
  id: number; code: string; name: string; domain: string; description: string; test_type: string; control_type: string;
  criticality: number; threshold: number; frequency: string; scope: string; enabled: boolean; owner: string | null;
  requirements: string[]; remediation: string;
}
export interface Assessment {
  id: number; control_id: number; control_code: string; control_name: string; jurisdiction: string; cycle: string; as_of: string;
  population: number; exceptions: number; pass_rate: number; result: string; severity: Severity | null; assessed_at: string;
}
export interface RiskRow {
  jurisdiction: string; name: string; as_of: string; cycle: string; control_effectiveness: number; open_gap_score: number;
  overdue_ratio: number; access_denial_rate: number; inherent_risk: number; residual_score: number; rating: Severity;
  drivers: { factor: string; contribution: number; label: string }[];
}
export interface PolicyVersion {
  id: number; version: string; status: string; change_summary: string; content: string; author: string;
  approved_by: string | null; approved_at: string | null; effective_date: string | null; created_at: string;
}
export interface Policy {
  id: number; code: string; title: string; doc_type: string; owner: string | null; status: string; current_version: string;
  review_cycle_months: number; last_reviewed: string; next_review_date: string; review_overdue: boolean;
  requirements: string[]; version_count: number; versions: PolicyVersion[];
}
export interface Stakeholder {
  id: number; name: string; title: string; function: string; email: string; jurisdiction: string | null; domain: string | null;
  open_gaps: number; critical_high: number; overdue: number; open_tasks: number; assets_owned: number;
  open_actions?: number; forums?: string[];
}
export interface Project {
  id: number; code: string; name: string; description: string; status: string; sponsor: string | null; start_date: string;
  target_date: string; progress: number; activities: { id: number; title: string; type: string; status: string; due_date: string }[];
}
export interface AuditEntry {
  id: number; timestamp: string; actor: string; action: string; entity_type: string; entity_id: string;
  jurisdiction: string | null; details: Record<string, any>; hash: string; prev_hash: string;
}
export interface LocalisationRecord {
  id: number; asset_id: number; asset_ref: string; asset_name: string; asset_jurisdiction: string; location_jurisdiction: string;
  location_type: string; hosting_region: string; personal_data: boolean; residency_required: boolean; verified_at: string;
  status: string; issue: string | null;
}
export interface Dashboard {
  as_of: string;
  kpis: { avg_residual_risk: number; control_effectiveness: number; open_gaps: number; critical_high_open: number;
    overdue_remediation: number; access_requests: number; denial_rate: number; latest_cycle: string };
  risk_by_jurisdiction: { code: string; name: string; residual_score: number; rating: Severity; control_effectiveness: number; open_gaps: number;
    drivers: { factor: string; contribution: number; label: string }[] }[];
  risk_trend: { code: string; as_of: string; cycle: string; residual_score: number }[];
  gaps_by_severity: Record<Severity, number>;
  gaps_by_status: Record<string, number>;
  decisions: Record<string, number>;
  control_results: Record<string, number>;
  top_gaps: Gap[];
  recent_activity: { timestamp: string; actor: string; action: string; entity_type: string; entity_id: string; jurisdiction: string | null }[];
}

// ================================================================ technology governance (/api/tech)
export type Group = "SE" | "IE";
export const GROUPS: Group[] = ["SE", "IE"];
export type Rag = "Green" | "Amber" | "Red";
export const RAGS: Rag[] = ["Green", "Amber", "Red"];

export interface KpiPoint { period: string; value: number; rag: Rag }
export interface ScorecardRow {
  code: string; name: string; category: string; unit: string; direction: "higher" | "lower"; green: number; amber: number;
  derived: boolean; value: number | null; rag: Rag | null; prev_value: number | null; trend: KpiPoint[];
}
export interface MeetingRow {
  id: number; meeting_ref: string; forum_id: number; forum_code: string; forum_name: string; forum_type: string; governance_group: Group;
  title: string; meeting_date: string; location: string; status: string; pack_due_date: string; pack_issued_at: string | null;
  pack_version: string | null; pack_late_days: number; minutes_due_date: string; minutes_circulated_at: string | null;
  minutes_approved_at: string | null; quorum_met: boolean | null; agenda_items: number; decisions: number; actions_raised: number | null;
}
export interface PortfolioSummary {
  projects: number; green: number; amber: number; red: number; budget_k: number; forecast_k: number; actuals_k: number; variance_pct: number;
}
export interface RecordRun { as_of: string; population: number; exceptions: number; pass_rate: number; actions_created?: number }
export interface TechSummary {
  reporting_date: string; groups: Record<Group, string>; kpi_period: string | null;
  scorecard: Record<Group, ScorecardRow[]>; rag_counts: Record<Group, Record<Rag, number>>;
  actions: {
    open: number; overdue: number; escalation_due: number; escalated_open: number; total: number; closed_30d: number;
    by_source: Record<string, number>; by_group: Record<Group, { open: number; overdue: number }>;
  };
  next_meetings: MeetingRow[];
  portfolio: Record<Group, PortfolioSummary>;
  resilience: {
    incidents_ytd: number; major_incidents_ytd: number; late_notifications: number; tests_ytd: number; tolerance_breaches_ytd: number;
    providers_critical: number; providers_exit_tested: number;
  };
  audit: { open: number; past_due: number; pending_validation: number; critical_high_open: number };
  record_checks: {
    latest_as_of: string | null; pass_rate: number | null; exceptions: number; records_tested: number; open_follow_ups: number; trend: RecordRun[];
  };
}
export interface LegalEntity {
  id: number; code: string; name: string; short_name: string; entity_type: string; jurisdiction: string; parent_code: string | null;
  governance_group: Group; regulators: string; regulated: boolean; dora_in_scope: boolean; description: string;
  head_of_technology: string | null; forums: string[];
}
export interface ForumMemberRow { stakeholder_id: number; name: string | null; title: string | null; role: string; voting: boolean; attendance_pct: number | null }
export interface Forum {
  id: number; code: string; name: string; forum_type: string; governance_group: Group; legal_entity: string | null; chair: string | null;
  secretary: string | null; frequency: string; quorum: number; parent_forum: string | null; purpose: string; tor_last_reviewed: string;
  tor_review_due: string; pack_lead_days: number; minutes_days: number; members: ForumMemberRow[]; meetings_held: number;
  next_meeting: { id: number; meeting_ref: string; meeting_date: string; status: string; pack_due_date: string } | null; open_actions: number;
}
export interface HistoryEntry { date: string; change: string; from?: string | number | null; to?: string | number | null; by?: string; reason?: string }
export interface GovAction {
  id: number; action_ref: string; source: string; governance_group: Group; legal_entity: string | null; title: string; description: string;
  owner_id: number | null; owner: string | null; owner_title: string | null; priority: string; raised_at: string;
  original_due_date: string | null; due_date: string | null; status: string; closed_at: string | null; closure_evidence: string | null;
  extension_count: number; escalated_to: string | null; escalated_at: string | null; overdue: boolean; days_overdue: number;
  escalation_due: boolean; meeting_id: number | null; meeting_ref: string | null; audit_issue_ref: string | null;
  resilience_test_ref: string | null; record_check_code: string | null; history: HistoryEntry[];
}
export interface AgendaRow {
  id: number; seq: number; title: string; item_type: string; topic: string; presenter: string | null; paper_ref: string | null;
  duration_minutes: number; start_time: string;
}
export interface MeetingDetail extends MeetingRow {
  agenda: AgendaRow[];
  attendance: { name: string | null; title: string | null; status: string; role: string; voting: boolean }[];
  minutes: { kind: string; text: string; decision_ref: string | null; agenda_seq: number | null }[];
  actions: GovAction[]; previous_meeting_ref: string | null; next_meeting_ref: string | null;
  chair: string | null; secretary: string | null; quorum: number;
}
export interface KpiSeriesPoint { period: string; value: number; rag: Rag; submitted_at: string; submitted_by: string; comment: string; late: boolean }
export interface KpiDef {
  code: string; name: string; category: string; unit: string; direction: "higher" | "lower"; green: number; amber: number; source: string;
  derived: boolean; owner: string | null; description: string; series: Record<Group, KpiSeriesPoint[]>;
}
export interface KpiPayload { periods: string[]; definitions: KpiDef[] }
export interface Objective {
  code: string; pillar: string; title: string; metric: string; unit: string; direction: "higher" | "lower"; baseline: number; current: number;
  target: number; target_date: string; owner: string | null; status: string; rag: Rag; progress_pct: number; projects: string[]; last_updated: string;
}
export interface Strategy {
  code: string; name: string; governance_group: Group; legal_entity: string | null; horizon: string; version: string; approved_by: string | null;
  approved_at: string; last_reviewed: string; review_due: string; owner: string | null; summary: string; objectives: Objective[];
}
export interface ProjectReport {
  period: string; report_date: string; rag_overall: Rag; rag_schedule: Rag; rag_budget: Rag; rag_scope: Rag; forecast_k: number;
  actuals_to_date_k: number; forecast_end: string; percent_complete: number; summary: string;
}
export interface TechProject {
  id: number; code: string; name: string; description: string; governance_group: Group; legal_entity: string | null;
  objective_code: string | null; objective_title: string | null; business_sponsor: string | null; tech_lead: string | null;
  product_owner: string | null; finance_partner: string | null; phase: string; regulatory_driver: string | null; budget_k: number;
  start_date: string; planned_end: string; latest: ProjectReport | null; ledger_to_date_k: number; reconciliation_variance_pct: number | null;
  history: { period: string; rag_overall: Rag; forecast_k: number; actuals_to_date_k: number; ledger_k: number; percent_complete: number }[];
}
export interface CriticalFunction {
  code: string; name: string; governance_group: Group; legal_entity: string | null; description: string; impact_tolerance_hours: number;
  owner: string | null; supporting_services: string[]; last_mapping_review: string; tests: number; breaches: number;
  last_test: { test_ref: string; test_date: string; recovery_hours: number; within_tolerance: boolean } | null;
}
export interface ResilienceTest {
  test_ref: string; function_code: string; function_name: string; governance_group: Group; test_date: string; scenario: string; test_type: string;
  recovery_hours: number; tolerance_hours: number; within_tolerance: boolean; findings: string; actions: string[];
}
export interface IctIncident {
  id: number; incident_ref: string; title: string; governance_group: Group; legal_entity: string | null; function_code: string | null;
  detected_at: string; classified_at: string | null; resolved_at: string | null; critical_service: boolean; clients_affected: number;
  clients_pct: number; counterparts_pct: number; transactions_pct: number; reputational: boolean; duration_hours: number; downtime_hours: number;
  member_states: number; data_loss: boolean; malicious_access: boolean; economic_impact_eur: number; classification: string; criteria_met: string[];
  initial_due: string | null; initial_sent: string | null; intermediate_due: string | null; intermediate_sent: string | null;
  final_due: string | null; final_sent: string | null; initial_on_time: boolean | null; root_cause: string; status: string;
}
export interface IctProvider {
  code: string; name: string; service: string; provider_type: string; governance_group: Group; supports_critical: boolean; functions: string[];
  contract_ref: string; contract_end: string; data_locations: string[]; substitutability: string; exit_plan: boolean;
  exit_plan_since: string | null; exit_tests: string[]; exit_plan_tested_at: string | null; exit_status: string;
  last_assessment: string | null; risk_rating: string; intra_group: boolean;
}
export interface ResiliencePayload { functions: CriticalFunction[]; tests: ResilienceTest[]; incidents: IctIncident[]; providers: IctProvider[] }
export interface AuditIssue {
  id: number; issue_ref: string; title: string; description: string; source: string; rating: Severity; governance_group: Group;
  legal_entity: string | null; raised_date: string; original_due: string; revised_due: string | null; extension_approved: boolean;
  effective_due: string; owner: string | null; status: string; closed_at: string | null; validated_by_audit: boolean; validated_at: string | null;
  past_due: boolean; days_to_due: number | null;
  actions: { action_ref: string; title: string; status: string; due_date: string | null; overdue: boolean; owner: string | null }[];
}
export interface CheckEvidence { key: string; ref: string; entity: string; id: number | string | number[]; group: Group; reason: string }
export interface RecordCheckRow {
  code: string; name: string; area: string; severity: Severity; description: string; follow_up: string; enabled: boolean;
  latest: { as_of: string; population: number; exceptions: number; pass_rate: number; actions_created: number; evidence: CheckEvidence[] } | null;
  history: RecordRun[];
}
export interface RecordChecksPayload { reporting_date: string; checks: RecordCheckRow[]; runs: RecordRun[]; open_follow_ups: number }
export interface IncidentFactsIn {
  critical_service: boolean; clients_affected: number; clients_pct: number; counterparts_pct: number; transactions_pct: number;
  reputational: boolean; duration_hours: number; downtime_hours: number; member_states: number; data_loss: boolean;
  malicious_access: boolean; economic_impact_eur: number;
}
export interface DoraResult {
  major: boolean; gate_met: boolean; route: string; criteria_met: string[]; criteria_labels: string[]; reasons: string[];
  deadlines: { initial: string; intermediate: string; final: string } | null; demo?: boolean;
}
