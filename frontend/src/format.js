const BASE = import.meta.env.VITE_API_URL || "";
const inrFmt = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const inr0 = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
export const inr = (v) => (v === null || v === undefined || v === "" ? "–" : inrFmt.format(Number(v)));
export const inrShort = (v) => {
  if (v === null || v === undefined) return "–";
  const n = Number(v);
  if (Math.abs(n) >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
  if (Math.abs(n) >= 1e5) return `₹${(n / 1e5).toFixed(2)} L`;
  return inr0.format(n);
};
export const date = (d) => (d ? new Date(d.length === 10 ? d + "T00:00:00" : d).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–");
export const ms = (v) => (v === undefined || v === null ? "" : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${v} ms`);

let CODES = {};
export const loadCodes = () => fetch(`${BASE}/api/codes`).then((r) => r.json()).then((c) => { CODES = c; }).catch(() => {});
export const codeText = (c) => CODES[c]?.title || c;
export const codeSeverity = (c) => CODES[c]?.severity;
export const issues = (codes) => (codes || []).filter((c) => codeSeverity(c) !== "info");

export const DECISION = {
  APPROVED: { label: "Approved", pill: "bg-emerald-50 text-emerald-700", dark: "bg-emerald-400/15 text-emerald-300", dot: "bg-emerald-500" },
  NEEDS_REVIEW: { label: "Needs review", pill: "bg-amber-50 text-amber-700", dark: "bg-amber-400/15 text-amber-300", dot: "bg-amber-500" },
  REJECTED: { label: "Rejected", pill: "bg-rose-50 text-rose-700", dark: "bg-rose-400/15 text-rose-300", dot: "bg-rose-500" },
  CREDIT_APPLIED: { label: "Credit applied", pill: "bg-sky-50 text-sky-700", dark: "bg-sky-400/15 text-sky-300", dot: "bg-sky-500" },
  ON_HOLD: { label: "On hold", pill: "bg-amber-50 text-amber-700", dark: "bg-amber-400/15 text-amber-300", dot: "bg-amber-500" },
  PAID: { label: "Paid", pill: "bg-slate-100 text-slate-600", dark: "bg-white/10 text-white/70", dot: "bg-slate-400" },
  CANCELLED: { label: "Cancelled", pill: "bg-slate-100 text-slate-500", dark: "bg-white/10 text-white/60", dot: "bg-slate-300" },
};

export const STAGE_LABEL = {
  intake: "Open file", security: "Check for hidden text", extraction: "Read invoice with AI",
  validation: "Check fields and maths", vendor: "Check vendor", duplicates: "Check for duplicates",
  po_match: "Find purchase order", reconciliation: "Compare with PO", credit_note: "Link credit note",
  decision: "Decide", explanation: "Write explanation with AI", po_link: "PO linked by a reviewer",
};
export const FILE_STAGES = ["intake", "security", "extraction"];
export const DOC_STAGES = {
  invoice: ["validation", "vendor", "duplicates", "po_match", "reconciliation", "decision", "explanation"],
  credit_note: ["validation", "vendor", "duplicates", "credit_note", "decision", "explanation"],
};
