import { useEffect, useState } from "react";
import { ClipboardList, Lock, LockOpen, Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { inr } from "../format";
import AddPurchaseOrder from "./AddPurchaseOrder";
import { Card, Table } from "./ui";

export default function PurchaseOrders({ refreshKey }) {
  const [pos, setPos] = useState([]);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState(null);
  const [added, setAdded] = useState(null);
  const [act, setAct] = useState(null);                 // { kind: "close" | "reopen" | "delete", po, note, error }
  const [notice, setNotice] = useState("");
  const load = () => api.pos().then(setPos).catch(() => {});
  useEffect(() => { if (!notice) return; const t = setTimeout(() => setNotice(""), 4000); return () => clearTimeout(t); }, [notice]);
  const start = (kind, po) => { setAct({ kind, po, note: "" }); window.scrollTo({ top: 0, behavior: "smooth" }); };
  const run = async () => {
    const { kind, po, note } = act;
    try {
      if (kind === "delete") await api.deletePo(po.po_number);
      else await (kind === "close" ? api.closePo : api.reopenPo)(po.po_number, note);
      setNotice(`${{ close: "Closed", reopen: "Reopened", delete: "Deleted" }[kind]} ${po.po_number}.`);
      setAct(null); load();
    } catch (x) { setAct((a) => ({ ...a, error: x.message })); }
  };
  useEffect(() => { load(); }, [refreshKey]);
  useEffect(() => { if (!added) return; const t = setTimeout(() => setAdded(null), 5000); return () => clearTimeout(t); }, [added]);
  return (
    <div className="space-y-6">
    {editing && <AddPurchaseOrder key={editing.po_number} editing={editing} onClose={() => setEditing(null)}
      onAdded={(po) => { setEditing(null); setNotice(`Saved ${po.po_number}: ${po.changed.join("; ")}.`); load(); }} />}
    {adding && <AddPurchaseOrder onClose={() => setAdding(false)} onAdded={(po) => { setAdding(false); setAdded(po); load().then(() => setTimeout(() => document.querySelector(".po-just-added")?.scrollIntoView({ behavior: "smooth", block: "center" }), 50)); }} />}
    {notice && <div className="rounded-xl bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-700">✓ {notice}</div>}
    {act && (
      <div className={`rounded-xl border px-4 py-3 text-sm ${act.kind === "delete" ? "border-rose-200 bg-rose-50" : "border-line bg-white"}`} role="alertdialog">
        {act.error ? (
          <div className="flex flex-wrap items-center gap-3">
            <span className="flex-1 font-semibold text-rose-700">{act.error}</span>
            {act.kind === "delete" && act.po.status === "OPEN" && <button className="btn-plain" onClick={() => setAct({ kind: "close", po: act.po, note: "" })}>Close instead</button>}
            <button className="btn-plain" onClick={() => setAct(null)}>Cancel</button>
          </div>
        ) : act.kind === "delete" ? (
          <div className="flex flex-wrap items-center gap-3">
            <span className="flex-1 text-rose-800">Delete <b>{act.po.po_number}</b> ({act.po.vendor_name}, {inr(act.po.total)})? Only a PO with no invoices against it can be deleted.</span>
            <button className="btn rounded-lg bg-rose-600 text-white hover:bg-rose-700" onClick={run}>Delete</button>
            <button className="btn-plain" onClick={() => setAct(null)}>Cancel</button>
          </div>
        ) : (
          <div>
            <div className="font-semibold">{act.kind === "close" ? "Close" : "Reopen"} {act.po.po_number} · {act.po.vendor_name}</div>
            <p className="mt-0.5 text-[13px] text-muted">{act.kind === "close"
              ? `Invoices quoting it will be held ("PO is closed"). ${inr(act.po.remaining)} is left unbilled.`
              : "Invoices can be billed against it again."} POs are closed or reopened, never edited.</p>
            <div className="mt-2 flex flex-wrap gap-2">
              <input autoFocus className="field min-w-0 flex-1" placeholder={act.kind === "close" ? "Why, e.g. Order cancelled by the requester" : "Why"}
                value={act.note} onChange={(e) => setAct((a) => ({ ...a, note: e.target.value }))} onKeyDown={(e) => e.key === "Enter" && run()} />
              <button className="btn-primary" disabled={act.note.trim().length < 3} onClick={run}>{act.kind === "close" ? "Close PO" : "Reopen PO"}</button>
              <button className="btn-plain" onClick={() => setAct(null)}>Cancel</button>
            </div>
          </div>
        )}
      </div>
    )}
    {added && <div className="rounded-xl bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-700">✓ Raised {added.po_number} for {added.vendor_name}, {inr(added.total)}. Invoices quoting it will now be matched against it.</div>}
    <Card title="Purchase orders" icon={ClipboardList} aside={
      <div className="flex flex-wrap items-center gap-3">
        <span className="text-sm text-muted">Left to bill = PO total minus approved and paid invoices</span>
        {!adding && <button className="btn-primary" onClick={() => setAdding(true)}><Plus size={15} /> Raise PO</button>}
      </div>}>
      <Table cols={[
        { key: "po_number", label: "PO", nowrap: true, render: (r) => <span className="font-semibold">{r.po_number}</span> },
        { key: "vendor_name", label: "Vendor" },
        { key: "description", label: "For", render: (r) => <span className="text-muted">{r.description}</span> },
        { key: "total", label: "Total", right: true, render: (r) => inr(r.total) },
        { key: "consumed", label: "Billed", right: true, render: (r) => inr(r.consumed) },
        { key: "remaining", label: "Left to bill", right: true, render: (r) => <b className={r.remaining < 0 ? "text-rose-600" : ""}>{inr(r.remaining)}</b> },
        { key: "bar", label: "Used", render: (r) => {
          const pct = r.total ? Math.min(100, (r.consumed / r.total) * 100) : 0;
          return (
            <div className="flex items-center gap-2">
              <div className="h-2 w-24 overflow-hidden rounded-full bg-page"><div className={`h-full rounded-full ${pct >= 99.9 ? "bg-emerald-500" : "bg-brand"}`} style={{ width: `${pct}%` }} /></div>
              <span className="num text-xs text-muted">{pct.toFixed(0)}%</span>
            </div>
          );
        } },
        { key: "status", label: "Status", render: (r) => <><span title={r.last_change ? `${r.last_change.action === "auto_close" ? "Closed automatically" : r.last_change.action === "close" ? "Closed" : "Reopened"}: ${r.last_change.note}` : undefined} className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${r.status === "OPEN" ? "bg-brand-soft text-brand" : "bg-slate-100 text-slate-500"}`}>{r.status === "OPEN" ? "Open" : "Closed"}</span>{r.status !== "OPEN" && r.last_change && <div className="mt-1 max-w-[180px] text-xs text-muted">{r.last_change.action === "auto_close" ? "Fully billed" : r.last_change.note}</div>}</> },
        { key: "actions", label: "", render: (r) => (
          <div className="flex justify-end gap-1">
            <button className="rounded-lg p-1.5 text-muted transition enabled:hover:bg-page enabled:hover:text-brand disabled:cursor-not-allowed disabled:opacity-30"
              disabled={r.invoice_count > 0} aria-label={`Edit ${r.po_number}`}
              title={r.invoice_count > 0 ? `Locked: ${r.invoice_count} invoice${r.invoice_count === 1 ? "" : "s"} against it. Close it and raise a new PO instead.` : "Edit (no invoice against it yet)"}
              onClick={() => { setAct(null); setAdding(false); setEditing(r); window.scrollTo({ top: 0, behavior: "smooth" }); }}><Pencil size={16} /></button>
            {r.status === "OPEN"
              ? <button className="rounded-lg p-1.5 text-muted transition hover:bg-page hover:text-ink" title="Close PO" aria-label={`Close ${r.po_number}`} onClick={() => start("close", r)}><Lock size={16} /></button>
              : <button className="rounded-lg p-1.5 text-muted transition hover:bg-page hover:text-ink" title="Reopen PO" aria-label={`Reopen ${r.po_number}`} onClick={() => start("reopen", r)}><LockOpen size={16} /></button>}
            <button className="rounded-lg p-1.5 text-muted transition hover:bg-rose-50 hover:text-rose-600" title="Delete PO" aria-label={`Delete ${r.po_number}`} onClick={() => start("delete", r)}><Trash2 size={16} /></button>
          </div>
        ) },
      ]} rows={pos.map((p) => ({ ...p, key: p.po_number, cls: added?.po_number === p.po_number ? "po-just-added bg-emerald-50" : "" }))} />
    </Card>
    </div>
  );
}
