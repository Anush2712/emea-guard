/**
 * TypeScript mirror of backend/app/engine/dora.py (DORA major ICT-related incident classification and
 * reporting deadlines, simplified), used by the static live demo. Parity with the Python engine is
 * enforced by dora.parity.test.ts against cases exported from the real engine.
 *
 * Classification: Commission Delegated Regulation (EU) 2024/1772, Articles 8 and 9. Critical services must be
 * affected; then the incident is major on a malicious unauthorised access that may result in data losses, or when
 * two or more other materiality thresholds are met. Deadlines: Commission Delegated Regulation (EU) 2025/301, Art. 5.
 * Datetimes are naive ISO strings (no zone) and are handled as UTC so the arithmetic matches Python exactly.
 */
import type { DoraResult, IncidentFactsIn } from "../types";

export const CLIENTS_PCT = 10.0;
export const CLIENTS_ABS = 100_000;
export const COUNTERPARTS_PCT = 30.0;
export const TRANSACTIONS_PCT = 10.0;
export const DURATION_HOURS = 24.0;
export const DOWNTIME_HOURS = 2.0;
export const MEMBER_STATES = 2;
export const ECONOMIC_EUR = 100_000.0;

export const CRITERIA_LABELS: Record<string, string> = {
  clients: "Clients, financial counterparts and transactions",
  reputational: "Reputational impact",
  duration: "Duration and service downtime",
  geographic: "Geographical spread",
  data_loss: "Data losses",
  economic: "Economic impact",
  malicious_access: "Malicious unauthorised access (may result in data losses)",
};

export interface Classification { major: boolean; gate_met: boolean; route: string; criteria_met: string[]; reasons: string[] }

/** Python's "{:g}" for the values used here (no trailing zeros, no exponent for normal magnitudes). */
const g = (n: number) => String(Number(n.toPrecision(6)));
const thousands = (n: number) => Math.round(n).toLocaleString("en-US");

export function thresholdsMet(f: IncidentFactsIn): [string[], string[]] {
  const met: string[] = [];
  const why: string[] = [];
  const clientHits: string[] = [];
  if (f.clients_pct > CLIENTS_PCT) clientHits.push(`${g(f.clients_pct)}% of clients (> ${g(CLIENTS_PCT)}%)`);
  if (f.clients_affected > CLIENTS_ABS) clientHits.push(`${thousands(f.clients_affected)} clients (> ${thousands(CLIENTS_ABS)})`);
  if (f.counterparts_pct > COUNTERPARTS_PCT) clientHits.push(`${g(f.counterparts_pct)}% of counterparts (> ${g(COUNTERPARTS_PCT)}%)`);
  if (f.transactions_pct > TRANSACTIONS_PCT) clientHits.push(`${g(f.transactions_pct)}% of daily transactions (> ${g(TRANSACTIONS_PCT)}%)`);
  if (clientHits.length) {
    met.push("clients");
    why.push("Clients: " + clientHits.join("; "));
  }
  if (f.reputational) {
    met.push("reputational");
    why.push("Reputational impact reported (media, complaints, regulatory or client loss)");
  }
  const dur: string[] = [];
  if (f.duration_hours > DURATION_HOURS) dur.push(`lasted ${g(f.duration_hours)}h (> ${g(DURATION_HOURS)}h)`);
  if (f.critical_service && f.downtime_hours > DOWNTIME_HOURS) dur.push(`critical service down ${g(f.downtime_hours)}h (> ${g(DOWNTIME_HOURS)}h)`);
  if (dur.length) {
    met.push("duration");
    why.push("Duration: " + dur.join("; "));
  }
  if (f.member_states >= MEMBER_STATES) {
    met.push("geographic");
    why.push(`Geographical spread: ${f.member_states} Member States (>= ${MEMBER_STATES})`);
  }
  if (f.data_loss) {
    met.push("data_loss");
    why.push("Data losses: availability, authenticity, integrity or confidentiality affected");
  }
  if (f.economic_impact_eur > ECONOMIC_EUR) {
    met.push("economic");
    why.push(`Economic impact EUR ${thousands(f.economic_impact_eur)} (> EUR ${thousands(ECONOMIC_EUR)})`);
  }
  return [met, why];
}

export function classify(f: IncidentFactsIn): Classification {
  const [met, why] = thresholdsMet(f);
  if (f.malicious_access) // Art. 6(c) meets the gate and Art. 8(1)(a) makes it major
    return { major: true, gate_met: true, route: "malicious access", criteria_met: ["malicious_access", ...met],
      reasons: ["A successful, malicious and unauthorised access occurred that may result in data losses; it counts as affecting critical services.", ...why] };
  if (!f.critical_service)
    return { major: false, gate_met: false, route: "critical services not affected", criteria_met: met,
      reasons: ["Critical services were not affected, so the incident cannot be major.", ...why] };
  if (met.length >= 2)
    return { major: true, gate_met: true, route: "two or more thresholds", criteria_met: met,
      reasons: [`Critical services affected and ${met.length} materiality thresholds met.`, ...why] };
  return { major: false, gate_met: true, route: "fewer than two thresholds", criteria_met: met,
    reasons: [`Critical services affected but only ${met.length} materiality threshold(s) met (2 needed).`, ...why] };
}

// ------------------------------------------------------------------ deadlines (naive ISO datetimes, handled as UTC)
const HOUR = 3_600_000;
const parse = (s: string) => Date.parse(s.length === 10 ? `${s}T00:00:00Z` : /[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`);
const fmt = (ms: number) => new Date(ms).toISOString().slice(0, 19);

export function addMonths(iso: string, months: number): string {
  const d = new Date(parse(iso));
  const m0 = d.getUTCMonth() + months;
  const y = d.getUTCFullYear() + Math.floor(m0 / 12);
  const m = ((m0 % 12) + 12) % 12;
  const lastDay = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return fmt(Date.UTC(y, m, Math.min(d.getUTCDate(), lastDay), d.getUTCHours(), d.getUTCMinutes(), d.getUTCSeconds()));
}

export function initialDeadline(detectedAt: string, classifiedAt: string): string {
  const det = parse(detectedAt), cls = parse(classifiedAt);
  if (cls - det <= 24 * HOUR) return fmt(Math.min(cls + 4 * HOUR, det + 24 * HOUR));
  return fmt(cls + 4 * HOUR);
}

export const intermediateDeadline = (initialSent: string) => fmt(parse(initialSent) + 72 * HOUR);
export const finalDeadline = (intermediateSent: string) => addMonths(intermediateSent, 1);

export function deadlines(detectedAt: string, classifiedAt: string, initialSent?: string | null, intermediateSent?: string | null) {
  const initial = initialDeadline(detectedAt, classifiedAt);
  const intermediate = intermediateDeadline(initialSent || initial);
  const final = finalDeadline(intermediateSent || intermediate);
  return { initial, intermediate, final };
}

/** Same response shape as POST /api/tech/dora/classify. */
export function classifyResponse(f: IncidentFactsIn, detectedAt?: string | null, classifiedAt?: string | null): DoraResult {
  const c = classify(f);
  let dl: DoraResult["deadlines"] = null;
  if (c.major) {
    const det = detectedAt || new Date().toISOString().slice(0, 19);
    dl = deadlines(det, classifiedAt || det);
  }
  return { ...c, criteria_labels: c.criteria_met.map((x) => CRITERIA_LABELS[x]), deadlines: dl };
}
