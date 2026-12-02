import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, ChevronDown, FileText, Clock, FileStack, PauseCircle, Search, ShieldAlert, Timer, Wallet } from "lucide-react";
import { api } from "../api";
import { DECISION, codeText, date, inr, inrShort, issues } from "../format";
import InvoicePanel from "./InvoicePanel";
import PdfViewer from "./PdfViewer";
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

// A segmented bar. Hovering (or tapping) a segment shows what it is and how much, just above it.
function Bar({ parts, height = "h-2.5", onPick }) {
  const [hover, setHover] = useState(null);
  const total = parts.reduce((a, p) => a + (p.value || 0), 0);
  let start = 0;
  const shown = parts.filter((p) => p.value > 0).map((p) => {
    const width = (p.value / total) * 100;
    const seg = { ...p, start, width };
    start += width;
    return seg;
  });
  const h = shown.find((p) => p.key === hover);
  return (
    <div className="relative" onMouseLeave={() => setHover(null)}>
      <div className={`flex overflow-hidden rounded-full bg-page ${height}`}>
        {shown.map((p) => (
          <div key={p.key} className={`${p.cls} ${onPick ? "cursor-pointer" : "cursor-default"} transition-opacity ${hover && hover !== p.key ? "opacity-60" : ""}`} style={{ width: `${p.width}%` }}
            onMouseEnter={() => setHover(p.key)} onClick={() => { setHover(p.key); onPick?.(p.key); }} aria-label={`${p.label}: ${p.text}`} />
        ))}
      </div>
      {h && (
        <div className="pointer-events-none absolute bottom-full z-10 mb-2 -translate-x-1/2 whitespace-nowrap rounded-lg bg-ink px-2.5 py-1.5 text-xs font-medium text-white shadow-lg"
          style={{ left: `clamp(70px, ${h.start + h.width / 2}%, calc(100% - 70px))` }}>
          {h.label}: <b className="num">{h.text}</b>{total > 0 && <span className="text-white/60"> · {Math.round((h.value / total) * 100)}%</span>}
        </div>
      )}
    </div>
  );
}

// A money card in the style of accounting tools: one total and a two-part bar. Click a part (on the bar or its
// label), or an aging row, to list the invoices in it; click one to open it.
function MoneyCard({ title, icon, sub, total, as_of, a, b, aging, agingSuffix, items, docs, onOpen, onPdf, daysText }) {
  const [sel, setSel] = useState(null);                // null | "a" | "b" | an aging label
  const pick = (k) => setSel((cur) => (cur === k ? null : k));
  const inGroup = (it) => sel === it.group || sel === it.bucket;
  const list = sel ? (items || []).filter(inGroup).map((it) => ({ ...it, doc: docs[it.invoice_id] })).filter((x) => x.doc)
    .sort((x, y) => y.days - x.days) : [];
  const showAging = sel === "b" || aging.some((x) => x.label === sel);
  const selLabel = sel === "a" ? a.label : sel === "b" ? b.label : `${sel} ${agingSuffix}`;
  return (
    <Card title={title} icon={icon} aside={<span className="text-xs text-muted">as of {date(as_of)}</span>}>
      <div className="px-5 pb-5 pt-1">
        <div className="text-[13px] text-muted">{sub}</div>
        <div className="num mt-0.5 text-2xl font-extrabold">{inr(total)}</div>
        <div className="mt-3">
          <Bar onPick={pick} parts={[{ key: "a", label: a.label, value: a.amount, text: inr(a.amount), cls: "bg-brand" },
            { key: "b", label: b.label, value: b.amount, text: inr(b.amount), cls: "bg-amber-500" }]} />
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          {[["a", a, "bg-brand"], ["b", b, "bg-amber-500"]].map(([k, x, dot]) => (
            <button key={k} onClick={() => pick(k)} aria-pressed={sel === k}
              className={`flex items-center gap-2 rounded-lg px-2 py-1 -mx-0.5 transition ${sel === k || (k === "b" && showAging) ? "bg-page" : "hover:bg-page"}`}>
              <span className={`h-2.5 w-2.5 rounded-sm ${dot}`} /> <span className="text-muted">{x.label}</span> <b className="num">{inr(x.amount)}</b>
              {k === "b" && <ChevronDown size={15} className={`text-muted transition-transform ${showAging ? "rotate-180" : ""}`} />}
            </button>
          ))}
        </div>
        {showAging && (
          <div className="mt-2 space-y-0.5 rounded-lg bg-page p-1.5 text-sm">
            {aging.map((x) => (
              <button key={x.label} onClick={() => pick(x.label)} disabled={!x.amount}
                className={`flex w-full justify-between rounded-md px-2 py-1 text-left transition disabled:cursor-default ${sel === x.label ? "bg-white shadow-sm" : "enabled:hover:bg-white/70"}`}>
                <span className="text-muted">{x.label} {agingSuffix}</span><span className="num font-semibold">{inr(x.amount)}</span>
              </button>
            ))}
          </div>
        )}
        {sel && (
          <div className="mt-3 overflow-hidden rounded-xl border border-line">
            <div className="flex items-center justify-between bg-page/60 px-3 py-2 text-xs font-bold uppercase tracking-wide text-muted">
              <span>{selLabel} · {list.length} invoice{list.length === 1 ? "" : "s"}</span>
              <button className="rounded px-1 normal-case text-muted hover:text-ink" onClick={() => setSel(null)} aria-label="Close list">✕</button>
            </div>
            {list.length === 0 && <div className="px-3 py-4 text-center text-sm text-faint">No invoices here.</div>}
            {list.map(({ doc: d, ...it }) => (
              <div key={d.invoice_id} role="button" tabIndex={0} onClick={() => onOpen(d)} onKeyDown={(e) => e.key === "Enter" && onOpen(d)}
                className="flex w-full cursor-pointer items-center gap-3 border-t border-line px-3 py-2.5 text-left text-sm transition first:border-0 hover:bg-brand-soft/50">
                <div className="min-w-0 flex-1">
                  <div className="font-semibold">{d.vendor_name}</div>
                  <div className="text-xs text-muted">{d.invoice_number}{d.source === "sample" && <SampleTag />} · {daysText(it)}</div>
                </div>
                <span className="num whitespace-nowrap font-semibold">{inr(d.total)}</span>
                <PdfButton d={d} onPdf={onPdf} />
              </div>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}

// What Kestrel owes vendors: approved invoices not yet paid, split by whether their due date has passed.
const Payables = ({ p, ...rest }) => p && <MoneyCard title="Total payables" icon={Wallet} sub={`Total unpaid bills (${p.count})`}
  total={p.total} as_of={p.as_of} a={{ label: "Current", amount: p.current }}
  b={{ label: "Overdue", amount: p.overdue }} aging={p.aging} agingSuffix="overdue" items={p.items}
  daysText={(it) => (it.days > 0 ? `${it.days} day${it.days === 1 ? "" : "s"} overdue` : `due ${date(it.due)}`)} {...rest} />;

// Invoices waiting for a person, split by how long they have waited.
const OnHold = ({ h, ...rest }) => h && <MoneyCard title="On hold" icon={PauseCircle} sub={`Invoices waiting for a reviewer (${h.count})`}
  total={h.total} as_of={h.as_of} a={{ label: `Held up to ${h.new_days} days`, amount: h.new }}
  b={{ label: `Waiting longer`, amount: h.old }} aging={h.aging} agingSuffix="waiting" items={h.items}
  daysText={(it) => (it.days === 0 ? "held today" : `waiting ${it.days} day${it.days === 1 ? "" : "s"}`)} {...rest} />;

// Opens the invoice's PDF without leaving the dashboard (only invoices that went through the app have one).
const PdfButton = ({ d, onPdf }) => d.run_id ? (
  <button onClick={(e) => { e.stopPropagation(); onPdf(d); }} aria-label={`View the PDF of ${d.invoice_number}`}
    className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line bg-white px-2 py-1 text-xs font-semibold text-muted transition hover:border-brand/40 hover:text-brand">
    <FileText size={13} /> PDF
  </button>
) : null;

// Sample invoices are loaded with the demo data (they come back after Reset); they open in a details panel.
const SampleTag = () => <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-500">Sample</span>;

function Breakdown({ by }) {
  const order = ["APPROVED", "CREDIT_APPLIED", "NEEDS_REVIEW", "REJECTED"];
  const total = order.reduce((a, k) => a + (by[k] || 0), 0);
  if (!total) return null;
  return (
    <Card title="Outcomes" icon={FileStack}>
      <div className="px-5 pb-5 pt-2">
        <Bar height="h-3" parts={order.map((k) => ({ key: k, label: DECISION[k].label, value: by[k] || 0,
          text: `${by[k] || 0} invoice${by[k] === 1 ? "" : "s"}`, cls: DECISION[k].dot }))} />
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

export default function Dashboard({ onOpenRun, refreshKey, onChange }) {
  const [stats, setStats] = useState(null);
  const [docs, setDocs] = useState([]);
  const [filter, setFilter] = useState("ALL");
  const [q, setQ] = useState("");
  const [history, setHistory] = useState(false);
  const [panel, setPanel] = useState(null);
  const [pdf, setPdf] = useState(null);               // invoice whose PDF is open over the dashboard           // an invoice with no run (sample or history) shown in a side panel
  // A processed invoice opens its run with every step; one without a run opens its details.
  const open = (d) => (d.run_id ? onOpenRun(d.run_id) : setPanel(d));
  const byId = useMemo(() => Object.fromEntries(docs.map((d) => [d.invoice_id, d])), [docs]);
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
        <Payables p={stats?.payables} docs={byId} onOpen={open} onPdf={setPdf} />
        <OnHold h={stats?.on_hold} docs={byId} onOpen={open} onPdf={setPdf} />
      </div>

      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <Card title="Waiting for review" icon={Clock} aside={<span className="text-sm text-muted">{queue.length} invoice{queue.length === 1 ? "" : "s"}</span>}>
          <Table empty="Nothing waiting. Everything processed so far was decided automatically." cols={[
            { key: "vendor_name", label: "Vendor", render: (r) => <span className="font-semibold">{r.vendor_name}</span> },
            { key: "invoice_number", label: "Invoice", nowrap: true, render: (r) => <>{r.invoice_number}{r.source === "sample" && <SampleTag />}</> },
            { key: "total", label: "Amount", right: true, render: (r) => inr(r.total) },
            { key: "why", label: "Reason", render: (r) => <span className="text-[13px] text-amber-700">{reasons(r)}</span> },
            { key: "pdf", label: "", render: (r) => <PdfButton d={r} onPdf={setPdf} /> },
          ]} rows={queue.map((d) => ({ ...d, key: d.invoice_id, onClick: () => open(d) }))} />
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
          { key: "status", label: "Status", render: (r) => <div className="flex flex-wrap items-center gap-1.5"><Pill status={r.status} />{!!r.security_hold && <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-600"><ShieldAlert size={12} /> Hidden text</span>}{r.vendor_status === "BLOCKED" && ["APPROVED", "NEEDS_REVIEW"].includes(r.status) && <span className="whitespace-nowrap rounded-full bg-rose-50 px-2 py-0.5 text-xs font-semibold text-rose-600" title={r.vendor_status_reason}>Vendor blocked</span>}</div> },
          { key: "why", label: "Notes", render: (r) => <span className="text-[13px] text-muted">{r.review_action ? `${{ approve: "Approved by a reviewer", reject: "Rejected by a reviewer", hold: "Held by a reviewer", link_po: "PO linked by a reviewer" }[r.review_action] || "Reviewed"}: ${r.review_note}` : reasons(r)}</span> },
          { key: "pdf", label: "", render: (r) => <PdfButton d={r} onPdf={setPdf} /> },
        ]} rows={shown.map((d) => ({ ...d, key: d.invoice_id, onClick: () => open(d), cls: d.source === "history" ? "opacity-70" : "" }))} />
      </Card>
      </div>
      {pdf && <PdfViewer doc={pdf} onClose={() => setPdf(null)} onOpenRun={onOpenRun} />}
      {panel && <InvoicePanel doc={panel} onClose={() => setPanel(null)} onChange={() => onChange?.()} />}
    </div>
  );
}
