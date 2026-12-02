import { useEffect, useState } from "react";
import { Building2, History, Pencil, Plus, Search, ShieldAlert, Trash2, X } from "lucide-react";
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

const EDIT_FIELDS = ["legal_name", "address", "city", "payment_terms_days", "contact_phone", "remit_email", "bank_name",
  "account_number", "ifsc", "status", "status_reason"];
const BANK = ["bank_name", "account_number", "ifsc"];
const when = (t) => (t ? new Date(t.replace(" ", "T") + "Z").toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");

// Editing a vendor. The GSTIN is fixed (a new GSTIN is a new vendor). Changing bank details, or blocking and
// unblocking, needs a note: a "we have a new bank account" email is the classic vendor fraud, so the change
// must say how it was verified. The server checks it all and logs every change.
function EditVendor({ vendor, preset = {}, onSaved, onClose }) {
  const start = Object.fromEntries(EDIT_FIELDS.map((k) => [k, vendor[k] == null ? "" : String(vendor[k])]));
  const [form, setForm] = useState({ ...start, ...preset, note: "" });
  const [errors, setErrors] = useState({});
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState(null);
  useEffect(() => { api.vendorChanges(vendor.vendor_id).then(setLog).catch(() => {}); }, [vendor.vendor_id]);
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((e) => ({ ...e, [k]: undefined })); setMsg(""); };
  const changed = EDIT_FIELDS.filter((k) => form[k].trim() !== start[k]);
  const bankChanged = changed.some((k) => BANK.includes(k));
  const statusChanged = changed.includes("status");
  const needNote = bankChanged || statusChanged;
  const p = { form, set, errors };

  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg("");
    const body = Object.fromEntries([...changed.map((k) => [k, form[k]]), ["note", form.note]]);
    if (form.status === "BLOCKED") body.status_reason = form.status_reason;
    try { onSaved(await api.editVendor(vendor.vendor_id, body)); }
    catch (x) { setErrors(x.fields || {}); setMsg(x.message); }
    finally { setBusy(false); }
  };

  return (
    <Card title={`Edit ${vendor.vendor_id}`} icon={Pencil} aside={<button type="button" className="rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink" onClick={onClose} aria-label="Close"><X size={18} /></button>}>
      <form onSubmit={submit} className="space-y-5 px-5 pb-5 pt-2">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Legal name" name="legal_name" className="lg:col-span-2" {...p} />
          <label className="flex flex-col gap-1">
            <span className="text-xs font-semibold text-muted">GSTIN</span>
            <input className="field cursor-not-allowed bg-page font-mono text-muted" value={vendor.gstin} readOnly aria-readonly="true" />
            {errors.gstin ? <span className="text-xs text-rose-600">{errors.gstin}</span> : <span className="text-xs text-faint">Fixed: a different GSTIN is a different vendor</span>}
          </label>
          <Field label="Registered address" name="address" className="lg:col-span-2" {...p} />
          <Field label="City" name="city" {...p} />
          <Field label="Bank" name="bank_name" {...p} />
          <Field label="Account number" name="account_number" inputMode="numeric" {...p} />
          <Field label="IFSC" name="ifsc" maxLength={11} {...p} />
          <Field label="Remittance email" name="remit_email" type="email" {...p} />
          <Field label="Phone" name="contact_phone" {...p} />
          <Field label="Payment terms (days)" name="payment_terms_days" inputMode="numeric" {...p} />
          <label className="flex flex-col gap-1">
            <span className="text-xs font-semibold text-muted">Status</span>
            <select className="field" value={form.status} onChange={(e) => set("status", e.target.value)}>
              <option value="APPROVED">Approved</option>
              <option value="BLOCKED">Blocked</option>
            </select>
          </label>
          {form.status === "BLOCKED" && <Field label="Blocked because" name="status_reason" placeholder="KYC documents expired" className="lg:col-span-2" {...p} />}
        </div>

        {needNote && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
            <div className="flex items-center gap-2 text-sm font-bold text-amber-800"><ShieldAlert size={16} />
              {bankChanged ? "Bank details are changing" : form.status === "BLOCKED" ? "Blocking this vendor" : "Unblocking this vendor"}</div>
            <p className="mt-1 text-[13px] text-amber-800/80">
              {bankChanged ? "A request to change bank details is the most common vendor fraud. Verify it on the phone number already on file (not one from the request) before saving."
                : form.status === "BLOCKED" ? "Their invoices will be rejected, even with an open PO." : "Their invoices can be paid again."}
            </p>
            <input className={`field mt-2 w-full bg-white ${errors.note ? "border-rose-400" : ""}`} value={form.note} onChange={(e) => set("note", e.target.value)}
              placeholder={bankChanged ? `How it was verified, e.g. "Called ${vendor.contact_phone || "the number on file"}, confirmed with accounts"` : "Why"} />
            {errors.note && <span className="text-xs text-rose-600">{errors.note}</span>}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-3">
          <button className="btn-primary" disabled={busy || !changed.length}>{busy ? "Saving…" : changed.length ? `Save ${changed.length} change${changed.length === 1 ? "" : "s"}` : "No changes"}</button>
          <button type="button" className="btn-plain" onClick={onClose}>Cancel</button>
          {msg && <span className="text-sm text-rose-600">{msg}</span>}
        </div>

        {log?.changes?.length > 0 && (
          <div className="border-t border-line pt-4">
            <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-muted"><History size={14} /> Change history</div>
            <ul className="space-y-1.5 text-[13px]">
              {log.changes.slice(0, 12).map((c, i) => (
                <li key={i} className="flex flex-wrap gap-x-2">
                  <span className="text-faint">{when(c.changed_at)}</span>
                  <span><b>{c.field_label}</b>: {c.old_value || "—"} → {c.new_value || "—"}</span>
                  {c.note && <span className="text-muted">({c.note})</span>}
                </li>
              ))}
            </ul>
          </div>
        )}
      </form>
    </Card>
  );
}

export default function Vendors({ refreshKey }) {
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [added, setAdded] = useState(null);
  const [editing, setEditing] = useState(null);
  const [deleting, setDeleting] = useState(null);       // { vendor, error? }
  const [notice, setNotice] = useState("");
  const load = () => api.vendors().then(setRows).catch(() => {});
  useEffect(() => { if (!notice) return; const t = setTimeout(() => setNotice(""), 4000); return () => clearTimeout(t); }, [notice]);
  const remove = async () => {
    try { await api.deleteVendor(deleting.vendor.vendor_id); setNotice(`Deleted ${deleting.vendor.vendor_id}, ${deleting.vendor.legal_name}.`); setDeleting(null); load(); }
    catch (x) { setDeleting((d) => ({ ...d, error: x.message })); }
  };
  useEffect(() => { load(); }, [refreshKey]);
  useEffect(() => { if (!added) return; const t = setTimeout(() => setAdded(null), 4000); return () => clearTimeout(t); }, [added]);

  const s = q.trim().toLowerCase();
  const shown = rows.filter((v) => !s || [v.vendor_id, v.legal_name, v.gstin, v.city, v.state].some((x) => (x || "").toLowerCase().includes(s)));

  return (
    <div className="space-y-6">
      {adding && <AddVendor onClose={() => setAdding(false)} onAdded={(v) => { setAdding(false); setAdded(v); load(); }} />}
      {editing && <EditVendor key={editing.vendor.vendor_id} vendor={editing.vendor} preset={editing.preset} onClose={() => setEditing(null)}
        onSaved={(v) => { setEditing(null); setNotice(`Saved ${v.vendor_id}: ${v.changed.length} change${v.changed.length === 1 ? "" : "s"}, logged.`); load(); }} />}
      {notice && <div className="rounded-xl bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-700">✓ {notice}</div>}
      {deleting && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm" role="alertdialog">
          {deleting.error
            ? <span className="flex-1 font-semibold text-rose-700">{deleting.error}</span>
            : <span className="flex-1 text-rose-800">Delete <b>{deleting.vendor.vendor_id}, {deleting.vendor.legal_name}</b>? This can't be undone.</span>}
          {deleting.error
            ? <>{deleting.vendor.status === "APPROVED" && <button className="btn-plain" onClick={() => { setEditing({ vendor: deleting.vendor, preset: { status: "BLOCKED" } }); setDeleting(null); window.scrollTo({ top: 0, behavior: "smooth" }); }}>Block instead</button>}
                <button className="btn-plain" onClick={() => setDeleting(null)}>Close</button></>
            : <><button className="btn rounded-lg bg-rose-600 text-white hover:bg-rose-700" onClick={remove}>Delete</button>
                <button className="btn-plain" onClick={() => setDeleting(null)}>Cancel</button></>}
        </div>
      )}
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
          { key: "actions", label: "", render: (v) => (
            <div className="flex justify-end gap-1">
              <button className="rounded-lg p-1.5 text-muted transition hover:bg-page hover:text-brand" aria-label={`Edit ${v.vendor_id}`} title="Edit"
                onClick={() => { setDeleting(null); setAdding(false); setEditing({ vendor: v }); window.scrollTo({ top: 0, behavior: "smooth" }); }}><Pencil size={16} /></button>
              <button className="rounded-lg p-1.5 text-muted transition hover:bg-rose-50 hover:text-rose-600" aria-label={`Delete ${v.vendor_id}`} title="Delete"
                onClick={() => { setEditing(null); setDeleting({ vendor: v }); window.scrollTo({ top: 0, behavior: "smooth" }); }}><Trash2 size={16} /></button>
            </div>
          ) },
        ]} rows={shown.map((v) => ({ ...v, key: v.vendor_id, cls: added?.vendor_id === v.vendor_id ? "bg-emerald-50/60" : "" }))} />
      </Card>
    </div>
  );
}
