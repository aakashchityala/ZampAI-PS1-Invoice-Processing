import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { api } from "../api";
import { DECISION, codeSeverity, codeText, date, inr } from "../format";
import { Pill } from "./ui";

// Details of an invoice that has no run to open: a sample loaded with the demo data, or older history.
// A held one can be approved or rejected here, the same way as on a processed invoice.
const SOURCE = {
  sample: "Sample invoice, loaded with the demo data. Reset demo puts it back as it was.",
  history: "From the invoice history, before this app. Used by the duplicate and PO-balance checks.",
};

function Row({ label, children }) {
  return (
    <div className="flex justify-between gap-4 py-1.5 text-sm">
      <span className="text-muted">{label}</span>
      <span className="text-right font-semibold">{children}</span>
    </div>
  );
}

export default function InvoicePanel({ doc, onClose, onChange }) {
  const [inv, setInv] = useState(doc);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { setInv(doc); setNote(""); setErr(""); }, [doc]);
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  if (!inv) return null;

  const codes = (inv.status_reason || "").startsWith("Reviewed:") ? [] : (inv.status_reason || "").split("; ").filter(Boolean);
  const due = inv.invoice_date && inv.payment_terms_days != null
    ? new Date(new Date(inv.invoice_date + "T00:00:00").getTime() + inv.payment_terms_days * 864e5).toISOString().slice(0, 10) : null;
  const act = async (action) => {
    setErr(""); setBusy(true);
    try {
      const r = await api.review(inv.invoice_id, action, note);
      setInv({ ...inv, ...r, review_action: action, review_note: note.trim() });
      onChange?.();
    } catch (x) { setErr(x.message); }
    finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-30 flex justify-end">
      <div className="absolute inset-0 bg-ink/30" onClick={onClose} />
      <aside className="relative flex h-full w-full max-w-md flex-col overflow-y-auto bg-white shadow-2xl" role="dialog" aria-label={`Invoice ${inv.invoice_number}`}>
        <div className="flex items-start gap-3 border-b border-line px-6 pb-4 pt-[calc(1.25rem+env(safe-area-inset-top,0px))]">
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold text-muted">{inv.document_type === "credit_note" ? "Credit note" : "Invoice"}</div>
            <h2 className="break-words text-xl font-extrabold">{inv.invoice_number}</h2>
            <div className="mt-0.5 text-sm text-muted">{inv.vendor_name}</div>
          </div>
          <button className="rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink" onClick={onClose} aria-label="Close"><X size={20} /></button>
        </div>

        <div className="space-y-6 px-6 py-5">
          <div className="flex flex-wrap items-center gap-2">
            <Pill big status={inv.status} />
            {!!inv.security_hold && <span className="rounded-full bg-rose-50 px-3 py-1 text-sm font-semibold text-rose-600">Hidden text</span>}
          </div>

          {codes.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-bold uppercase tracking-wide text-muted">Why</div>
              {codes.map((c) => {
                const sev = codeSeverity(c);
                return <div key={c} className={`rounded-lg px-3 py-2 text-sm font-semibold ${sev === "reject" ? "bg-rose-50 text-rose-700" : sev === "review" ? "bg-amber-50 text-amber-800" : "bg-page text-muted"}`}>{codeText(c)}</div>;
              })}
            </div>
          )}

          <div className="divide-y divide-line rounded-xl border border-line px-4 py-1">
            <Row label="Invoice date">{date(inv.invoice_date)}</Row>
            {due && <Row label={`Due (${inv.payment_terms_days} days)`}>{date(due)}</Row>}
            <Row label="Purchase order">{inv.po_numbers?.replaceAll(";", ", ") || "–"}</Row>
            <Row label="Taxable value"><span className="num">{inr(inv.subtotal)}</span></Row>
            <Row label="GST"><span className="num">{inr(inv.tax_amount)}</span></Row>
            <Row label="Total"><span className="num text-base">{inr(inv.total)}</span></Row>
          </div>

          {inv.review_action && (
            <div className="rounded-xl bg-page px-4 py-3 text-sm">
              <span className="font-semibold">{{ approve: "Approved by a reviewer", reject: "Rejected by a reviewer", link_po: "PO linked by a reviewer" }[inv.review_action] || "Reviewed"}:</span> <span className="text-muted">{inv.review_note}</span>
            </div>
          )}

          {inv.status === "NEEDS_REVIEW" && (
            <div>
              <div className="mb-2 text-sm font-bold">Your decision</div>
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason (kept in the record)" className="field w-full" />
              <div className="mt-2 flex gap-2">
                <button className="btn-plain flex-1" disabled={busy} onClick={() => act("reject")}>Reject</button>
                <button className="btn-primary flex-1" disabled={busy} onClick={() => act("approve")}>Approve</button>
              </div>
              {err && <p className="mt-1.5 text-xs text-rose-600">{err}</p>}
            </div>
          )}

          {SOURCE[inv.source] && <p className="text-xs text-muted">{SOURCE[inv.source]}{inv.source === "sample" ? " There is no PDF or step-by-step run for it." : ""}</p>}
          {!DECISION[inv.status] && <p className="text-xs text-muted">Status: {inv.status}</p>}
        </div>
      </aside>
    </div>
  );
}
