import { AlertTriangle, Check, Loader2, Minus, X } from "lucide-react";
import { DECISION, codeSeverity, codeText } from "../format";

export function Pill({ status, dark, big }) {
  const d = DECISION[status] || { label: status, pill: "bg-slate-100 text-slate-600", dark: "bg-white/10 text-white/70" };
  return <span className={`inline-flex items-center whitespace-nowrap rounded-full font-semibold ${big ? "px-3 py-1 text-sm" : "px-2.5 py-0.5 text-xs"} ${dark ? d.dark : d.pill}`}>{d.label}</span>;
}

export function Issue({ code, message, dark }) {
  const sev = codeSeverity(code);
  const c = sev === "reject" ? (dark ? "text-rose-300" : "text-rose-600") : sev === "review" ? (dark ? "text-amber-300" : "text-amber-700") : (dark ? "text-white/60" : "text-muted");
  return (
    <div title={code}>
      <div className={`font-semibold ${c}`}>{codeText(code)}</div>
      {message && <div className={`text-[13px] ${dark ? "text-white/60" : "text-muted"}`}>{message}</div>}
    </div>
  );
}

export function Mark({ status }) {
  const base = "flex h-6 w-6 shrink-0 items-center justify-center rounded-full";
  if (status === "running") return <span className={`${base} bg-brand text-white`}><Loader2 size={14} className="animate-spin" /></span>;
  if (status === "pass") return <span className={`${base} bg-emerald-500/20 text-emerald-300`}><Check size={14} strokeWidth={3} /></span>;
  if (status === "warn") return <span className={`${base} bg-amber-400/20 text-amber-300`}><AlertTriangle size={13} strokeWidth={2.5} /></span>;
  if (status === "fail") return <span className={`${base} bg-rose-400/20 text-rose-300`}><X size={14} strokeWidth={3} /></span>;
  if (status === "skip") return <span className={`${base} bg-white/10 text-white/50`}><Minus size={14} /></span>;
  return <span className={`${base} border border-dashed border-white/25`} />;
}

export function Table({ cols, rows, empty = "Nothing here yet.", dark }) {
  const head = dark ? "text-white/50 border-white/10" : "text-muted border-line";
  const row = dark ? "border-white/10" : "border-line";
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className={`border-b text-left ${head}`}>
            {cols.map((c) => <th key={c.key} className={`px-3 py-2.5 text-xs font-bold uppercase tracking-wide ${c.right ? "text-right" : ""}`}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && <tr><td colSpan={cols.length} className={`px-3 py-6 text-center ${dark ? "text-white/50" : "text-faint"}`}>{empty}</td></tr>}
          {rows.map((r, i) => (
            <tr key={r.key ?? i} onClick={r.onClick} className={`border-b last:border-0 ${row} ${r.onClick ? (dark ? "cursor-pointer hover:bg-white/5" : "cursor-pointer hover:bg-brand-soft/50") : ""} ${r.cls || ""}`}>
              {cols.map((c) => <td key={c.key} className={`px-3 py-2.5 align-top ${c.right ? "num whitespace-nowrap text-right" : ""} ${c.nowrap ? "whitespace-nowrap" : ""}`}>{c.render ? c.render(r) : r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Card({ title, icon: Icon, aside, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || aside) && (
        <div className="flex flex-wrap items-center gap-3 px-5 pb-2 pt-4">
          {Icon && <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand-soft text-brand"><Icon size={16} /></span>}
          <h2 className="text-base font-bold">{title}</h2>
          {aside && <div className="ml-auto">{aside}</div>}
        </div>
      )}
      {children}
    </section>
  );
}
