import { useEffect, useState } from "react";
import { Building2, Plus, Search, X } from "lucide-react";
import { api } from "../api";
import { Card, Table } from "./ui";

const BUYER_STATE = "29";            // Kestrel is in Karnataka: vendors there charge CGST + SGST, others IGST
const EMPTY = { legal_name: "", gstin: "", city: "", address: "",
  payment_terms_days: "30", contact_phone: "", bank_name: "", account_number: "", ifsc: "", remit_email: "" };

function Field({ label, name, form, set, errors, hint, className = "", ...rest }) {
  const err = errors[name];
  return (
    <label className={`flex flex-col gap-1 ${className}`}>
      <span className="text-xs font-semibold text-muted">{label}</span>
      <input {...rest} value={form[name]} onChange={(e) => set(name, e.target.value)}
        className={`field ${err ? "border-rose-400 focus:border-rose-500" : ""}`} />
      {err ? <span className="text-xs text-rose-600">{err}</span> : hint && <span className="text-xs text-faint">{hint}</span>}
    </label>
  );
}

function AddVendor({ onAdded, onClose }) {
  const [form, setForm] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); };
  const g = form.gstin.trim().toUpperCase();
  const gstHint = g.length === 15 ? `PAN ${g.slice(2, 12)} · state code ${g.slice(0, 2)} · ${g.slice(0, 2) === BUYER_STATE ? "CGST + SGST" : "IGST"}` : "PAN and state are read from the GSTIN";
  const p = { form, set, errors };

  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg("");
    try { onAdded(await api.addVendor(form)); }
    catch (x) { setErrors(x.fields || {}); setMsg(x.message); }
    finally { setBusy(false); }
  };

  return (
    <Card title="Add a vendor" icon={Plus} aside={<button type="button" className="rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink" onClick={onClose} aria-label="Close"><X size={18} /></button>}>
      <form onSubmit={submit} className="space-y-5 px-5 pb-5 pt-2">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Legal name" name="legal_name" placeholder="Sahyadri Packaging Solutions Pvt Ltd" className="lg:col-span-2" {...p} />
          <Field label="GSTIN" name="gstin" placeholder="27AAHCS7741K1ZU" maxLength={15} hint={gstHint} {...p} />
          <Field label="Registered address" name="address" className="lg:col-span-2" {...p} />
          <Field label="City" name="city" {...p} />
          <Field label="Bank" name="bank_name" placeholder="HDFC Bank" {...p} />
          <Field label="Account number" name="account_number" inputMode="numeric" {...p} />
          <Field label="IFSC" name="ifsc" placeholder="HDFC0001234" maxLength={11} {...p} />
          <Field label="Remittance email" name="remit_email" type="email" {...p} />
          <Field label="Phone (optional)" name="contact_phone" {...p} />
          <Field label="Payment terms (days)" name="payment_terms_days" inputMode="numeric" {...p} />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={busy}>{busy ? "Checking…" : "Add vendor"}</button>
          <button type="button" className="btn-plain" onClick={onClose}>Cancel</button>
          {msg && <span className="text-sm text-rose-600">{msg}</span>}
        </div>
      </form>
    </Card>
  );
}

export default function Vendors({ refreshKey }) {
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState(null);
  const load = () => api.vendors().then(setRows).catch(() => {});
  useEffect(() => { load(); }, [refreshKey]);
  useEffect(() => { if (!added) return; const t = setTimeout(() => setAdded(null), 4000); return () => clearTimeout(t); }, [added]);

  const s = q.trim().toLowerCase();
  const shown = rows.filter((v) => !s || [v.vendor_id, v.legal_name, v.gstin, v.city, v.state].some((x) => (x || "").toLowerCase().includes(s)));

  return (
    <div className="space-y-6">
      {adding && <AddVendor onClose={() => setAdding(false)} onAdded={(v) => { setAdding(false); setAdded(v); load(); }} />}
      {added && <div className="rounded-xl bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-700">✓ Added {added.vendor_id}, {added.legal_name}. Invoices from this GSTIN are now matched to it.</div>}
      <Card title="Vendor master" icon={Building2} aside={
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-0 flex-1 sm:flex-none">
            <Search size={15} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
            <input className="field w-full pl-8 sm:w-56" placeholder="Search name, GSTIN, city" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          {!adding && <button className="btn-primary" onClick={() => setAdding(true)}><Plus size={15} /> Add vendor</button>}
        </div>}>
        <Table empty="No vendors match." cols={[
          { key: "vendor_id", label: "ID", nowrap: true, render: (v) => <span className="font-semibold">{v.vendor_id}</span> },
          { key: "legal_name", label: "Vendor", render: (v) => <div><div className="font-semibold">{v.legal_name}</div><div className="text-xs text-muted">{v.city}{v.city && v.state ? ", " : ""}{v.state}</div></div> },
          { key: "gstin", label: "GSTIN", nowrap: true, render: (v) => <div><div className="num font-mono text-[13px]">{v.gstin}</div><div className="text-xs text-muted">{v.state_code === BUYER_STATE ? "CGST + SGST" : "IGST"}</div></div> },
          { key: "bank", label: "Bank", render: (v) => <div title={`${v.account_number} · ${v.ifsc}`}><div>{v.bank_name}</div><div className="num text-xs text-muted">••••{(v.account_number || "").slice(-4)} · {v.ifsc}</div></div> },
          { key: "terms", label: "Terms", nowrap: true, render: (v) => `${v.payment_terms_days} days` },
          { key: "open_pos", label: "Open POs", right: true },
          { key: "status", label: "Status", render: (v) => v.status === "APPROVED"
            ? <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">Approved</span>
            : <span className="rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-600" title={v.status_reason}>Blocked{v.status_reason ? `: ${v.status_reason}` : ""}</span> },
        ]} rows={shown.map((v) => ({ ...v, key: v.vendor_id, cls: added?.vendor_id === v.vendor_id ? "bg-emerald-50/60" : "" }))} />
      </Card>
    </div>
  );
}
