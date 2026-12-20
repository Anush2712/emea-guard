import { useEffect, useState } from "react";
import type { Group, Rag as RagT } from "../types";
import { tabKeys } from "./ui";

// Status colour always comes with an icon and a label (same convention as the severity badges).
const RAG_CLASS: Record<string, string> = { Green: "b-good", Amber: "b-warn", Red: "b-bad" };
const RAG_ICON: Record<string, string> = { Green: "●", Amber: "◆", Red: "▲" };
export const RAG_COLOR: Record<string, string> = { Green: "#0aac23", Amber: "#f2a600", Red: "#dc3c3d" };

export function Rag({ r, label }: { r: RagT | string | null | undefined; label?: string }) {
  if (!r) return <span className="faint">—</span>;
  return <span className={`badge ${RAG_CLASS[r] ?? "b-neutral"}`}><span aria-hidden>{RAG_ICON[r] ?? "○"}</span>{label ?? r}</span>;
}

export function RagCounts({ counts }: { counts: Partial<Record<string, number>> }) {
  return (
    <span className="row" style={{ gap: 6 }}>
      {(["Green", "Amber", "Red"] as const).map((r) => <Rag key={r} r={r} label={`${counts[r] ?? 0} ${r}`} />)}
    </span>
  );
}

/** Inline SVG sparkline; the last point is coloured by its RAG status. */
export function Spark({ values, rags, width = 110, height = 30, color = "#2f5bea", label }: {
  values: (number | null)[]; rags?: (string | null)[]; width?: number; height?: number; color?: string; label?: string;
}) {
  const pts = values.map((v, i) => [i, v] as const).filter((p): p is readonly [number, number] => p[1] !== null && Number.isFinite(p[1]));
  if (pts.length < 2) return <svg width={width} height={height} aria-hidden />;
  const ys = pts.map((p) => p[1]);
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || 1;
  const pad = 3;
  const x = (i: number) => pad + (i / Math.max(1, values.length - 1)) * (width - 2 * pad);
  const y = (v: number) => height - pad - ((v - lo) / span) * (height - 2 * pad);
  const d = pts.map((p, k) => `${k ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
  const last = pts[pts.length - 1];
  const lastRag = rags?.[last[0]];
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label={label ?? `Trend from ${pts[0][1]} to ${last[1]}`}>
      <path d={d} fill="none" stroke={color} strokeWidth={1.6} strokeLinejoin="round" strokeLinecap="round" opacity={0.85} />
      <circle cx={x(last[0])} cy={y(last[1])} r={3.2} fill={lastRag ? RAG_COLOR[lastRag] ?? color : color} stroke="#fff" strokeWidth={1.2} />
    </svg>
  );
}

const GROUP_KEY = "emea-guard-tech-group";
export const GROUP_LABEL: Record<Group, string> = { SE: "EMEA Guard Bank SE", IE: "Ireland" };

/** Governance group (SE or Ireland), remembered across pages for this browser. */
export function useGroup(): [Group, (g: Group) => void] {
  const [g, setG] = useState<Group>(() => {
    try { return (localStorage.getItem(GROUP_KEY) as Group) === "IE" ? "IE" : "SE"; } catch { return "SE"; }
  });
  useEffect(() => { try { localStorage.setItem(GROUP_KEY, g); } catch { /* storage unavailable */ } }, [g]);
  return [g, setG];
}

export function GroupSwitch({ value, onChange, all }: { value: Group | "ALL"; onChange: (g: any) => void; all?: boolean }) {
  const opts: [Group | "ALL", string][] = [...(all ? [["ALL", "Both groups"] as [Group | "ALL", string]] : []), ["SE", GROUP_LABEL.SE], ["IE", GROUP_LABEL.IE]];
  return (
    <div className="tabs" role="tablist" aria-label="Governance group" style={{ marginBottom: 0 }}>
      {opts.map(([k, l]) => (
        <button key={k} role="tab" aria-selected={value === k} tabIndex={value === k ? 0 : -1} className={value === k ? "on" : ""}
          onClick={() => onChange(k)} onKeyDown={(e) => tabKeys(e, opts.map((o) => o[0]), value, onChange)}>{l}</button>
      ))}
    </div>
  );
}

export const fmtM = (k: number | null | undefined) => (k === null || k === undefined ? "—" : `EUR ${(k / 1000).toLocaleString("en-IE", { maximumFractionDigits: 1, minimumFractionDigits: 1 })}m`);
export const fmtK = (k: number | null | undefined) => (k === null || k === undefined ? "—" : `${Math.round(k).toLocaleString("en-IE")}k`);
export const fmtPct = (v: number | null | undefined, digits = 1) => (v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(digits)}%`);

export function fmtVal(v: number | null | undefined, unit: string) {
  if (v === null || v === undefined) return "—";
  if (unit === "%") return `${Number(v.toFixed(2))}%`;
  if (unit === "hours") return `${Number(v.toFixed(1))}h`;
  return String(Number(v.toFixed(1)));
}

/** "2026-11-26T08:15:00" -> "26 Nov 08:15" (UTC, as stored). */
export function fmtStamp(s: string | null | undefined) {
  if (!s) return "—";
  const d = new Date(s.endsWith("Z") ? s : `${s}Z`);
  return d.toLocaleString("en-IE", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
}

export const hoursBetween = (a: string, b: string) => (Date.parse(`${b}Z`) - Date.parse(`${a}Z`)) / 3600000;

/** "2026-10" -> "Oct 2026" (a two-digit year reads like a day of the month). */
export const monthLabel = (period: string) => new Date(`${period}-01T00:00:00Z`).toLocaleDateString("en-IE", { month: "short", year: "numeric", timeZone: "UTC" });
export const monthShort = (period: string) => new Date(`${period}-01T00:00:00Z`).toLocaleDateString("en-IE", { month: "short", timeZone: "UTC" });
