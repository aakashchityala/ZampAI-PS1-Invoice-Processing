import { useEffect, useState } from "react";
import { ClipboardList, Plus } from "lucide-react";
import { api } from "../api";
import { inr } from "../format";
import AddPurchaseOrder from "./AddPurchaseOrder";
import { Card, Table } from "./ui";

export default function PurchaseOrders({ refreshKey }) {
  const [pos, setPos] = useState([]);
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState(null);
  const load = () => api.pos().then(setPos).catch(() => {});
  useEffect(() => { load(); }, [refreshKey]);
  useEffect(() => { if (!added) return; const t = setTimeout(() => setAdded(null), 5000); return () => clearTimeout(t); }, [added]);
  return (
    <div className="space-y-6">
    {adding && <AddPurchaseOrder onClose={() => setAdding(false)} onAdded={(po) => { setAdding(false); setAdded(po); load().then(() => setTimeout(() => document.querySelector(".po-just-added")?.scrollIntoView({ behavior: "smooth", block: "center" }), 50)); }} />}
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
        { key: "status", label: "Status", render: (r) => <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${r.status === "OPEN" ? "bg-brand-soft text-brand" : "bg-slate-100 text-slate-500"}`}>{r.status === "OPEN" ? "Open" : "Closed"}</span> },
      ]} rows={pos.map((p) => ({ ...p, key: p.po_number, cls: added?.po_number === p.po_number ? "po-just-added bg-emerald-50" : "" }))} />
    </Card>
    </div>
  );
}
