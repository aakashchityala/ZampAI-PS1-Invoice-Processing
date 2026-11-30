import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Clock, FileStack, Search, ShieldAlert, Timer, Zap } from "lucide-react";
import { api } from "../api";
import { DECISION, codeText, date, inr, inrShort, issues } from "../format";
import { Card, Pill, Table } from "./ui";

function Stat({ icon: Icon, tint, value, label }) {
  return (
    <div className="card flex items-center gap-4 p-5">
      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${tint}`}><Icon size={20} /></span>
      <div className="min-w-0">
        <div className="num text-2xl font-extrabold leading-tight">{value ?? "–"}</div>
        <div className="truncate text-[13px] text-muted">{label}</div>
      </div>
    </div>
  );
}

function Breakdown({ by }) {
  const order = ["APPROVED", "CREDIT_APPLIED", "NEEDS_REVIEW", "REJECTED"];
  const total = order.reduce((a, k) => a + (by[k] || 0), 0);
  if (!total) return null;
  return (
    <Card title="Outcomes" icon={FileStack}>
      <div className="px-5 pb-5 pt-2">
        <div className="flex h-3 overflow-hidden rounded-full bg-page">
          {order.filter((k) => by[k]).map((k) => <div key={k} className={DECISION[k].dot} style={{ width: `${(by[k] / total) * 100}%` }} />)}
        </div>
        <div className="mt-4 grid grid-cols-2 gap-3">
          {order.map((k) => (
            <div key={k} className="flex items-center gap-2 text-sm">
              <span className={`h-2.5 w-2.5 rounded-full ${DECISION[k].dot}`} />
              <span className="text-muted">{DECISION[k].label}</span>
              <span className="num ml-auto font-bold">{by[k] || 0}</span>
            </div>
          ))}
        </div>
      </div>
    </Card>
  );
}

export default function Dashboard({ onOpenRun, refreshKey }) {
  const [stats, setStats] = useState(null);
  const [docs, setDocs] = useState([]);
  const [filter, setFilter] = useState("ALL");
  const [q, setQ] = useState("");
  const [history, setHistory] = useState(false);
  useEffect(() => {
    Promise.all([api.stats(), api.documents()]).then(([s, d]) => { setStats(s); setDocs(d); });
  }, [refreshKey]);
  const shown = useMemo(() => docs.filter((d) => (history || d.source === "pipeline"))
    .filter((d) => filter === "ALL" || d.status === filter)
    .filter((d) => !q || `${d.vendor_name} ${d.invoice_number} ${d.po_numbers}`.toLowerCase().includes(q.toLowerCase())), [docs, filter, q, history]);
  const queue = docs.filter((d) => d.status === "NEEDS_REVIEW" && d.source === "pipeline");
  const reasons = (r) => issues((r.status_reason || "").split("; ")).map(codeText).join(", ");

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6">
        <Stat icon={FileStack} tint="bg-brand-soft text-brand" value={stats?.documents} label="Documents processed" />
        <Stat icon={Zap} tint="bg-sky-50 text-sky-600" value={stats?.straight_through_pct != null ? `${stats.straight_through_pct}%` : "–"} label="Decided automatically" />
        <Stat icon={CheckCircle2} tint="bg-emerald-50 text-emerald-600" value={inrShort(stats?.approved_value)} label="Approved to pay" />
        <Stat icon={Clock} tint="bg-amber-50 text-amber-600" value={inrShort(stats?.held_value)} label={`Waiting for review (${queue.length})`} />
        <Stat icon={ShieldAlert} tint="bg-rose-50 text-rose-500" value={stats?.security_holds} label="Hidden-text PDFs caught" />
        <Stat icon={Timer} tint="bg-violet-50 text-violet-600" value={stats?.median_seconds != null ? `${stats.median_seconds}s` : "–"} label="Typical time per file" />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card title="Waiting for review" icon={Clock} aside={<span className="text-sm text-muted">{queue.length} invoice{queue.length === 1 ? "" : "s"}</span>}>
          <Table empty="Nothing waiting. Everything processed so far was decided automatically." cols={[
            { key: "vendor_name", label: "Vendor", render: (r) => <span className="font-semibold">{r.vendor_name}</span> },
            { key: "invoice_number", label: "Invoice", nowrap: true },
            { key: "total", label: "Amount", right: true, render: (r) => inr(r.total) },
            { key: "why", label: "Reason", render: (r) => <span className="text-[13px] text-amber-700">{reasons(r)}</span> },
          ]} rows={queue.map((d) => ({ ...d, key: d.invoice_id, onClick: () => onOpenRun(d.run_id) }))} />
        </Card>
        {stats && <Breakdown by={stats.by_status} />}
      </div>

      <Card title="All documents" icon={FileStack} aside={
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-line bg-white px-3 py-1.5">
            <Search size={15} className="text-faint" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search vendor, invoice or PO" className="w-52 text-sm outline-none" />
          </div>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} className="field py-1.5">
            <option value="ALL">All statuses</option>
            {["APPROVED", "NEEDS_REVIEW", "REJECTED", "CREDIT_APPLIED"].map((s) => <option key={s} value={s}>{DECISION[s].label}</option>)}
          </select>
          <label className="flex items-center gap-1.5 text-[13px] text-muted"><input type="checkbox" className="accent-[#6c5ce7]" checked={history} onChange={(e) => setHistory(e.target.checked)} /> Older history</label>
        </div>
      }>
        <Table empty="Nothing processed yet. Open Invoices and run one." cols={[
          { key: "invoice_date", label: "Date", nowrap: true, render: (r) => <span className="text-muted">{date(r.invoice_date)}</span> },
          { key: "vendor_name", label: "Vendor", render: (r) => <span className="font-semibold">{r.vendor_name}</span> },
          { key: "invoice_number", label: "Invoice", nowrap: true, render: (r) => <>{r.invoice_number}{r.document_type === "credit_note" && <span className="ml-1 text-xs text-muted">credit</span>}</> },
          { key: "po_numbers", label: "PO", nowrap: true, render: (r) => <span className="text-muted">{r.po_numbers?.replaceAll(";", ", ")}</span> },
          { key: "total", label: "Amount", right: true, render: (r) => <span className="font-semibold">{inr(r.total)}</span> },
          { key: "status", label: "Status", render: (r) => <Pill status={r.status} /> },
          { key: "why", label: "Notes", render: (r) => <span className="text-[13px] text-muted">{r.review_action ? `Reviewed: ${r.review_note}` : reasons(r)}</span> },
        ]} rows={shown.map((d) => ({ ...d, key: d.invoice_id, onClick: d.run_id ? () => onOpenRun(d.run_id) : undefined, cls: d.source !== "pipeline" ? "opacity-70" : "" }))} />
      </Card>
    </div>
  );
}
