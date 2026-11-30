import { inr } from "../format";
import { Issue, Table } from "./ui";

const where = (l) => (Array.isArray(l) ? l.map(where).join("; ") : l && typeof l === "object"
  ? [l.page && `page ${l.page}`, l.size_pt && `${l.size_pt} pt`, l.color && `colour ${l.color}`, l.why].filter(Boolean).join(", ") : l);
const show = (v) => (v !== null && typeof v === "object" && !Array.isArray(v) ? JSON.stringify(v) : Array.isArray(v) ? v.join(", ") : v);

function KV({ items }) {
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-[13px]">
      {items.filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => (
        <div key={k} className="contents"><dt className="text-white/45">{k}</dt><dd className="num text-white/90">{show(v)}</dd></div>
      ))}
    </dl>
  );
}

/* The "Extracted" tab: what the AI read, laid out like a metadata sheet. */
export function Extracted({ docs, cached }) {
  return (
    <div className="space-y-7">
      {docs.map((d, i) => (
        <div key={i}>
          {docs.length > 1 && <div className="mb-3 text-xs font-bold uppercase tracking-wider text-white/45">Document {i + 1}: {d.document_type?.replace("_", " ")}</div>}
          <KV items={[
            ["Number", d.invoice_number], ["Date", d.invoice_date], ["Vendor", d.vendor_name], ["Vendor GSTIN", d.vendor_gstin],
            ["Billed to GSTIN", d.buyer_gstin], ["PO", (d.po_references || []).join(", ") || "none printed"],
            ["Reverses", d.referenced_invoice], ["Bank", d.bank?.account_number ? `${d.bank.bank_name || ""} ····${String(d.bank.account_number).slice(-4)}` : null],
          ]} />
          {d.lines?.length > 0 && (
            <div className="mt-5">
              <div className="grid grid-cols-[1fr_auto_auto] gap-x-4 border-b border-white/10 pb-2 text-xs font-bold uppercase tracking-wide text-white/45">
                <span>Item</span><span className="text-right">Qty</span><span className="text-right">Amount</span>
              </div>
              {d.lines.map((l, j) => (
                <div key={j} className="grid grid-cols-[1fr_auto_auto] gap-x-4 border-b border-white/5 py-2 text-[13px]">
                  <span className="text-white/85">{l.description}</span>
                  <span className="num text-right text-white/70">{l.quantity ?? "–"}</span>
                  <span className="num text-right text-white/90">{inr(l.amount)}</span>
                </div>
              ))}
            </div>
          )}
          <div className="mt-4 space-y-1.5 text-[13px]">
            {d.subtotal != null && <div className="flex justify-between text-white/70"><span>Subtotal</span><span className="num">{inr(d.subtotal)}</span></div>}
            {(d.tax_lines || []).map((t, j) => <div key={j} className="flex justify-between text-white/70"><span>{t.tax_type} {t.rate_percent}%</span><span className="num">{inr(t.amount)}</span></div>)}
            <div className="flex justify-between border-t border-white/10 pt-2.5 text-base font-extrabold text-white"><span>Total</span><span className="num">{inr(d.total)}</span></div>
          </div>
        </div>
      ))}
      <p className="text-xs text-white/40">{cached ? "Read earlier and served from cache: no new AI call." : "Read by Claude from the PDF."}</p>
    </div>
  );
}

function Reconciliation({ data }) {
  return (
    <div className="space-y-3">
      {data.lines?.length > 0 && <Table dark cols={[
        { key: "description", label: "Line" },
        { key: "unit_price", label: "Price", right: true, render: (r) => inr(r.unit_price) },
        { key: "po_unit_price", label: "PO price", right: true, render: (r) => r.po_unit_price != null ? inr(r.po_unit_price) : <span className="text-amber-300">not on PO</span> },
      ]} rows={data.lines.map((l) => ({ ...l, key: l.line }))} />}
      {(data.pos || []).map((p) => (
        <KV key={p.po_number} items={[["PO", p.po_number], ["Left before", inr(p.remaining_before)], ["This invoice", inr(p.this_invoice)], ["Left after", inr(p.remaining_after)]]} />
      ))}
    </div>
  );
}

export default function StageDetails({ stage }) {
  const { stage: name, data = {}, findings } = stage;
  const f0 = findings?.[0];
  let body = null;
  if (name === "reconciliation" && !stage.skipped) body = <Reconciliation data={data} />;
  else if (name === "po_match") body = <KV items={[["How", data.how], ["Matched", (data.pos || []).map((p) => `${p.po_number} (${inr(p.remaining)} left)`).join("; ")]]} />;
  else if (name === "security") body = f0 ? (
    <div className="space-y-2">
      {f0.details?.hidden_text && <blockquote className="border-l-2 border-rose-400 pl-3 text-[13px] italic text-rose-200">{f0.details.hidden_text}</blockquote>}
      <KV items={[["Where", where(f0.details?.location)], ["Effect", "Kept as evidence only; no rule reads it"]]} />
    </div>) : <p className="text-[13px] text-white/60">Every piece of text was checked for size and colour. Nothing hidden.</p>;
  else if (name === "explanation") body = <KV items={[["Written by", data.source === "ai" ? data.model : "template"], ["Note", data.note]]} />;
  else if (name === "intake") body = <KV items={[["Pages", data.pages], ["Read as", data.path === "text" ? "text" : "image (scanned)"]]} />;
  else if (name === "extraction") body = <p className="text-[13px] text-white/60">See the Extracted tab for every field.</p>;
  else if (name === "vendor" && data.vendor_id) body = <KV items={[["Vendor", `${data.legal_name} (${data.vendor_id})`], ["Status", data.status], ["Pays in", data.payment_terms_days && `${data.payment_terms_days} days`]]} />;
  else if (name === "credit_note" && data.referenced) body = <KV items={[["Reverses", `${data.referenced.invoice_number}, ${inr(data.referenced.total)}`], ["Its status", data.referenced.status]]} />;
  const showFindings = name !== "security" && findings?.length > 0;
  return (
    <div className="space-y-3">
      {showFindings && <ul className="space-y-2">{findings.map((f, i) => <li key={i}><Issue dark code={f.code} message={f.message} /></li>)}</ul>}
      {body}
    </div>
  );
}
