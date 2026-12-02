import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, ChevronDown, Clock, FileStack, PauseCircle, Search, ShieldAlert, Timer, Wallet } from "lucide-react";
import { api } from "../api";
import { DECISION, codeText, date, inr, inrShort, issues } from "../format";
import { Card, Pill, Table } from "./ui";

function Stat({ icon: Icon, tint, value, label, onClick, active }) {
  const Tag = onClick ? "button" : "div";
  return (
    <Tag onClick={onClick} className={`card flex items-center gap-4 p-5 text-left ${onClick ? "transition hover:border-brand/40 hover:shadow-sm" : ""} ${active ? "border-brand ring-2 ring-brand/15" : ""}`}>
      <span className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${tint}`}><Icon size={20} /></span>
      <div className="min-w-0">
        <div className="num text-2xl font-extrabold leading-tight">{value ?? "–"}</div>
        <div className="text-[13px] leading-snug text-muted">{label}{onClick && <span className="ml-1 text-brand">→</span>}</div>
      </div>
    </Tag>
  );
}

// A money card in the style of accounting tools: one total, a two-part bar, and an aging breakdown on click.
function MoneyCard({ title, icon, sub, total, as_of, a, b, aging, agingSuffix }) {
  const [open, setOpen] = useState(false);
  const pct = total ? (a.amount / total) * 100 : 0;
  return (
    <Card title={title} icon={icon} aside={<span className="text-xs text-muted">as of {date(as_of)}</span>}>
      <div className="px-5 pb-5 pt-1">
        <div className="text-[13px] text-muted">{sub}</div>
        <div className="num mt-0.5 text-2xl font-extrabold">{inr(total)}</div>
        <div className="mt-3 flex h-2.5 overflow-hidden rounded-full bg-page">
          {total > 0 && <><div className="bg-brand" style={{ width: `${pct}%` }} /><div className="flex-1 bg-amber-500" /></>}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1 text-sm">
          <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-sm bg-brand" /> <span className="text-muted">{a.label}</span> <b className="num">{inr(a.amount)}</b></span>
          <button className="flex items-center gap-2" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            <span className="h-2.5 w-2.5 rounded-sm bg-amber-500" /> <span className="text-muted">{b.label}</span> <b className="num">{inr(b.amount)}</b>
            <ChevronDown size={15} className={`text-muted transition-transform ${open ? "rotate-180" : ""}`} />
          </button>
        </div>
        {open && (
          <div className="mt-3 space-y-1.5 rounded-lg bg-page px-3 py-2.5 text-sm">
            {aging.map((x) => (
              <div key={x.label} className="flex justify-between"><span className="text-muted">{x.label} {agingSuffix}</span><span className="num font-semibold">{inr(x.amount)}</span></div>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}

// What Kestrel owes vendors: approved invoices not yet paid, split by whether their due date has passed.
const Payables = ({ p }) => p && <MoneyCard title="Total payables" icon={Wallet} sub={`Total unpaid bills (${p.count})`}
  total={p.total} as_of={p.as_of} a={{ label: "Current", amount: p.current }}
  b={{ label: "Overdue", amount: p.overdue }}
  aging={p.aging} agingSuffix="overdue" />;

// Invoices waiting for a person, split by how long they have waited.
const OnHold = ({ h }) => h && <MoneyCard title="On hold" icon={PauseCircle} sub={`Invoices waiting for a reviewer (${h.count})`}
  total={h.total} as_of={h.as_of} a={{ label: `Held up to ${h.new_days} days`, amount: h.new }}
  b={{ label: `Waiting longer`, amount: h.old }} aging={h.aging} agingSuffix="waiting" />;

// Sample invoices are loaded with the demo data (they come back after Reset); they have no run to open.
const SampleTag = () => <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-500">Sample</span>;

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
  const shown = useMemo(() => docs.filter((d) => (history || d.source !== "history"))
    .filter((d) => filter === "ALL" || (filter === "HIDDEN_TEXT" ? d.security_hold : d.status === filter))
    .filter((d) => !q || `${d.vendor_name} ${d.invoice_number} ${d.po_numbers}`.toLowerCase().includes(q.toLowerCase())), [docs, filter, q, history]);
  const queue = docs.filter((d) => d.status === "NEEDS_REVIEW" && d.source !== "history");
  const listRef = useRef();
  // A tile click shows those invoices in "All documents" (click again to show everything).
  const showOnly = (f) => { setFilter((cur) => (cur === f ? "ALL" : f)); setHistory(false); setQ("");
    requestAnimationFrame(() => listRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })); };
  const reasons = (r) => issues((r.status_reason || "").split("; ")).map(codeText).join(", ");

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        <Stat icon={FileStack} tint="bg-brand-soft text-brand" value={stats?.documents} label="Documents processed" />
        <Stat icon={CheckCircle2} tint="bg-emerald-50 text-emerald-600" value={inrShort(stats?.approved_value)} label="Approved to pay" />
        <Stat icon={Clock} tint="bg-amber-50 text-amber-600" value={inrShort(stats?.held_value)} label={`Waiting for review (${queue.length})`} onClick={() => showOnly("NEEDS_REVIEW")} active={filter === "NEEDS_REVIEW"} />
        <Stat icon={ShieldAlert} tint="bg-rose-50 text-rose-500" value={stats?.security_holds} label="Hidden-text PDFs caught" onClick={() => showOnly("HIDDEN_TEXT")} active={filter === "HIDDEN_TEXT"} />
        <Stat icon={Timer} tint="bg-violet-50 text-violet-600" value={stats?.median_seconds != null ? `${stats.median_seconds}s` : "–"} label="Typical time per file" />
      </div>

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-2">
        <Payables p={stats?.payables} />
        <OnHold h={stats?.on_hold} />
      </div>

      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card title="Waiting for review" icon={Clock} aside={<span className="text-sm text-muted">{queue.length} invoice{queue.length === 1 ? "" : "s"}</span>}>
          <Table empty="Nothing waiting. Everything processed so far was decided automatically." cols={[
            { key: "vendor_name", label: "Vendor", render: (r) => <span className="font-semibold">{r.vendor_name}</span> },
            { key: "invoice_number", label: "Invoice", nowrap: true, render: (r) => <>{r.invoice_number}{r.source === "sample" && <SampleTag />}</> },
            { key: "total", label: "Amount", right: true, render: (r) => inr(r.total) },
            { key: "why", label: "Reason", render: (r) => <span className="text-[13px] text-amber-700">{reasons(r)}</span> },
          ]} rows={queue.map((d) => ({ ...d, key: d.invoice_id, onClick: d.run_id ? () => onOpenRun(d.run_id) : undefined }))} />
        </Card>
        {stats && <Breakdown by={stats.by_status} />}
      </div>

      <div ref={listRef} className="scroll-mt-20">
      <Card title="All documents" icon={FileStack} aside={
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-line bg-white px-3 py-1.5">
            <Search size={15} className="text-faint" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search vendor, invoice or PO" className="w-full min-w-0 text-sm outline-none sm:w-52" />
          </div>
          <select value={filter} onChange={(e) => setFilter(e.target.value)} className="field py-1.5">
            <option value="ALL">All statuses</option>
            {["APPROVED", "NEEDS_REVIEW", "REJECTED", "CREDIT_APPLIED"].map((s) => <option key={s} value={s}>{DECISION[s].label}</option>)}
            <option value="HIDDEN_TEXT">Hidden text caught</option>
          </select>
          <label className="flex items-center gap-1.5 text-[13px] text-muted"><input type="checkbox" className="accent-[#6c5ce7]" checked={history} onChange={(e) => setHistory(e.target.checked)} /> Older history</label>
        </div>
      }>
        <Table empty={filter === "ALL" && !q ? "Nothing processed yet. Open Invoices and run one." : "No invoices match. Click the tile again or choose All statuses."} cols={[
          { key: "invoice_date", label: "Date", nowrap: true, render: (r) => <span className="text-muted">{date(r.invoice_date)}</span> },
          { key: "vendor_name", label: "Vendor", render: (r) => <span className="font-semibold">{r.vendor_name}</span> },
          { key: "invoice_number", label: "Invoice", nowrap: true, render: (r) => <>{r.invoice_number}{r.document_type === "credit_note" && <span className="ml-1 text-xs text-muted">credit</span>}{r.source === "sample" && <SampleTag />}</> },
          { key: "po_numbers", label: "PO", nowrap: true, render: (r) => <span className="text-muted">{r.po_numbers?.replaceAll(";", ", ")}</span> },
          { key: "total", label: "Amount", right: true, render: (r) => <span className="font-semibold">{inr(r.total)}</span> },
          { key: "status", label: "Status", render: (r) => <div className="flex flex-wrap items-center gap-1.5"><Pill status={r.status} />{!!r.security_hold && <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-600"><ShieldAlert size={12} /> Hidden text</span>}</div> },
          { key: "why", label: "Notes", render: (r) => <span className="text-[13px] text-muted">{r.review_action ? `Reviewed: ${r.review_note}` : reasons(r)}</span> },
        ]} rows={shown.map((d) => ({ ...d, key: d.invoice_id, onClick: d.run_id ? () => onOpenRun(d.run_id) : undefined, cls: d.source === "history" ? "opacity-70" : "" }))} />
      </Card>
      </div>
    </div>
  );
}
