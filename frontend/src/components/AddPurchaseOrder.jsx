import { useEffect, useMemo, useState } from "react";
import { Pencil, Plus, Trash2, X } from "lucide-react";
import { api } from "../api";
import { inr } from "../format";
import { Card } from "./ui";

// Raising a PO. In a real company procurement does this (usually in the ERP); here it lets a demo show the whole
// story: add a vendor, raise their PO, then upload their invoice and watch it match. The server checks everything
// and works out every amount; the totals shown here are only a preview.
const BUYER_STATE = "29";
const LINE = { description: "", hsn_sac: "", qty: "", uom: "NOS", unit_price: "" };
const num = (v) => Number(String(v).replace(/,/g, "")) || 0;

function Err({ e }) {
  return e ? <span className="text-xs text-rose-600">{e}</span> : null;
}

// editing: an existing PO (only offered while no invoice uses or quotes it). Its number stays; a reason is required.
export default function AddPurchaseOrder({ onAdded, onClose, editing }) {
  const [vendors, setVendors] = useState([]);
  const [meta, setMeta] = useState(null);
  const [form, setForm] = useState(editing
    ? { vendor_id: editing.vendor_id, po_number: editing.po_number, po_date: editing.po_date, department: editing.department || "",
        description: editing.description || "", tax_rate_pct: String(editing.tax_rate_pct ?? 18), note: "" }
    : { vendor_id: "", po_number: "", po_date: "", department: "", description: "", tax_rate_pct: "18" });
  const [lines, setLines] = useState(editing
    ? editing.lines.map((l) => ({ description: l.description, hsn_sac: l.hsn_sac, qty: String(l.qty), uom: l.uom, unit_price: String(l.unit_price), item_code: l.item_code }))
    : [{ ...LINE }]);
  const [errors, setErrors] = useState({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.vendors().then((v) => setVendors(v.filter((x) => x.status === "APPROVED")));
    api.newPo().then((m) => { setMeta(m); if (!editing) setForm((f) => ({ ...f, po_number: m.po_number, po_date: m.today })); });
  }, []);

  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); setMsg(""); };
  const setLine = (i, k, v) => {
    setLines((ls) => ls.map((l, j) => (j === i ? { ...l, [k]: v } : l)));
    setErrors((e) => ({ ...e, [`lines.${i}.${k}`]: undefined, lines: undefined })); setMsg("");
  };
  const vendor = vendors.find((v) => v.vendor_id === form.vendor_id);
  const sub = useMemo(() => lines.reduce((a, l) => a + num(l.qty) * num(l.unit_price), 0), [lines]);
  const tax = Math.round(sub * num(form.tax_rate_pct)) / 100;
  const taxType = vendor ? (vendor.state_code === BUYER_STATE ? "CGST + SGST" : "IGST") : "GST";

  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg("");
    try { onAdded(await (editing ? api.editPo(editing.po_number, { ...form, lines }) : api.addPo({ ...form, lines }))); }
    catch (x) { setErrors(x.fields || {}); setMsg(x.message); }
    finally { setBusy(false); }
  };
  const field = (k) => `field w-full ${errors[k] ? "border-rose-400 focus:border-rose-500" : ""}`;

  return (
    <Card title={editing ? `Edit ${editing.po_number}` : "Raise a purchase order"} icon={editing ? Pencil : Plus} aside={<button type="button" className="rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink" onClick={onClose} aria-label="Close"><X size={18} /></button>}>
      <form onSubmit={submit} className="space-y-5 px-5 pb-5 pt-2">
        <p className="-mt-1 text-[13px] text-muted">{editing
          ? "No invoice has been checked against this PO yet, so it can still be corrected. Once one is, it is locked."
          : "In production, POs come from procurement (the ERP). Invoices are then matched against them."}</p>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1 sm:col-span-2">
            <span className="text-xs font-semibold text-muted">Vendor</span>
            <select className={field("vendor_id")} value={form.vendor_id} onChange={(e) => set("vendor_id", e.target.value)}>
              <option value="">Choose a vendor…</option>
              {vendors.map((v) => <option key={v.vendor_id} value={v.vendor_id}>{v.vendor_id} · {v.legal_name}</option>)}
            </select>
            {errors.vendor_id ? <Err e={errors.vendor_id} /> : <span className="text-xs text-faint">{vendor ? `${vendor.state}: invoices must charge ${taxType}` : "Blocked vendors can't get a PO"}</span>}
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-semibold text-muted">PO number</span>
            <input className={`${field("po_number")} ${editing ? "cursor-not-allowed bg-page text-muted" : ""}`} value={form.po_number} readOnly={!!editing} onChange={(e) => set("po_number", e.target.value)} />
            <Err e={errors.po_number} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-semibold text-muted">PO date</span>
            <input type="date" max={meta?.today} className={field("po_date")} value={form.po_date} onChange={(e) => set("po_date", e.target.value)} />
            {errors.po_date ? <Err e={errors.po_date} /> : <span className="text-xs text-faint">Invoices dated before this are held</span>}
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-semibold text-muted">Department</span>
            <input className={field("department")} placeholder="Admin" value={form.department} onChange={(e) => set("department", e.target.value)} />
            <Err e={errors.department} />
          </label>
          <label className="flex flex-col gap-1 sm:col-span-2">
            <span className="text-xs font-semibold text-muted">For</span>
            <input className={field("description")} placeholder="Printer toner, Q1" value={form.description} onChange={(e) => set("description", e.target.value)} />
            <Err e={errors.description} />
          </label>
          <label className="flex flex-col gap-1">
            <span className="text-xs font-semibold text-muted">GST rate</span>
            <select className={field("tax_rate_pct")} value={form.tax_rate_pct} onChange={(e) => set("tax_rate_pct", e.target.value)}>
              {(meta?.gst_rates || [0, 5, 12, 18, 28]).map((r) => <option key={r} value={r}>{r}%</option>)}
            </select>
            <Err e={errors.tax_rate_pct} />
          </label>
        </div>

        <div>
          <div className="mb-2 text-xs font-bold uppercase tracking-wide text-muted">Lines</div>
          <div className="mb-1.5 hidden gap-2 px-0.5 text-xs font-semibold text-muted sm:grid sm:grid-cols-[minmax(0,3fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,0.9fr)_minmax(0,1.3fr)_36px]">
            <span>Description</span><span>HSN/SAC</span><span>Qty</span><span>Unit</span><span>Rate (₹)</span><span />
          </div>
          <div className="space-y-3">
            {lines.map((l, i) => {
              const e = (k) => errors[`lines.${i}.${k}`];
              const f = (k) => `field w-full ${e(k) ? "border-rose-400" : ""}`;
              return (
                <div key={i} className="grid grid-cols-2 gap-2 rounded-xl border border-line p-3 sm:grid-cols-[minmax(0,3fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,0.9fr)_minmax(0,1.3fr)_36px] sm:items-start sm:border-0 sm:p-0">
                  <div className="col-span-2 sm:col-span-1"><input className={f("description")} placeholder="Item description" value={l.description} onChange={(ev) => setLine(i, "description", ev.target.value)} aria-label="Description" /><Err e={e("description")} /></div>
                  <div><input className={f("hsn_sac")} placeholder="HSN/SAC" inputMode="numeric" value={l.hsn_sac} onChange={(ev) => setLine(i, "hsn_sac", ev.target.value)} aria-label="HSN/SAC" /><Err e={e("hsn_sac")} /></div>
                  <div><input className={f("qty")} placeholder="Qty" inputMode="decimal" value={l.qty} onChange={(ev) => setLine(i, "qty", ev.target.value)} aria-label="Quantity" /><Err e={e("qty")} /></div>
                  <div><input className={f("uom")} placeholder="Unit" value={l.uom} onChange={(ev) => setLine(i, "uom", ev.target.value)} aria-label="Unit" /><Err e={e("uom")} /></div>
                  <div><input className={f("unit_price")} placeholder="Rate (₹)" inputMode="decimal" value={l.unit_price} onChange={(ev) => setLine(i, "unit_price", ev.target.value)} aria-label="Rate" /><Err e={e("unit_price")} /></div>
                  <div className="col-span-2 flex items-center justify-between gap-2 sm:col-span-1 sm:h-[38px] sm:justify-end">
                    <span className="num text-sm font-semibold sm:hidden">{inr(num(l.qty) * num(l.unit_price))}</span>
                    <button type="button" disabled={lines.length === 1} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}
                      className="rounded-lg p-2 text-muted transition hover:bg-page hover:text-rose-600 disabled:opacity-30" aria-label={`Remove line ${i + 1}`}><Trash2 size={16} /></button>
                  </div>
                </div>
              );
            })}
          </div>
          <Err e={errors.lines} />
          <button type="button" className="btn-plain mt-3" onClick={() => setLines((ls) => [...ls, { ...LINE }])}><Plus size={15} /> Add line</button>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-4 border-t border-line pt-4">
          <div className="flex flex-wrap items-center gap-3">
            {editing && (
              <div className="w-full">
                <span className="mb-1 block text-xs font-semibold text-muted">Why the change (kept in the record)</span>
                <input className={`field w-full ${errors.note ? "border-rose-400" : ""}`} placeholder="What was wrong, e.g. Order agreed by phone on 28 Nov; rate typed wrong"
                  value={form.note} onChange={(e) => set("note", e.target.value)} />
                <Err e={errors.note} />
              </div>
            )}
            <button className="btn-primary" disabled={busy}>{busy ? "Checking…" : editing ? "Save changes" : "Raise PO"}</button>
            <button type="button" className="btn-plain" onClick={onClose}>Cancel</button>
            {msg && <span className="text-sm text-rose-600">{msg}</span>}
          </div>
          <div className="min-w-[220px] space-y-1 text-sm">
            <div className="flex justify-between gap-6"><span className="text-muted">Taxable value</span><span className="num">{inr(sub)}</span></div>
            <div className="flex justify-between gap-6"><span className="text-muted">{taxType} @ {form.tax_rate_pct}%</span><span className="num">{inr(tax)}</span></div>
            <div className="flex justify-between gap-6 text-base font-bold"><span>PO total</span><span className="num">{inr(sub + tax)}</span></div>
          </div>
        </div>
      </form>
    </Card>
  );
}
