import { useEffect, useState } from "react";
import { Check, Copy, Loader2, Mail, Send, Sparkles } from "lucide-react";
import { api } from "../api";
import { DECISION, codeSeverity, codeText, inr } from "../format";
import { Issue, Pill } from "./ui";

function VendorEmail({ runId, doc }) {
  const [copied, setCopied] = useState(false);
  const [sent, setSent] = useState(false);
  const [sending, setSending] = useState(false);
  const [err, setErr] = useState("");
  const [mail, setMail] = useState(null);                 // {send, to}: real sending is configured on the server
  const [notice, setNotice] = useState(null);             // short-lived confirmation: {text, fading}
  useEffect(() => { api.health().then((h) => setMail(h.email || null)).catch(() => {}); }, []);
  // Already sent earlier (e.g. reopened from the dashboard): no send button.
  useEffect(() => {
    api.documents().then((all) => {
      if (all.some((d) => d.run_id === runId && d.doc_index === doc.doc_index && d.email_sent_at)) setSent(true);
    }).catch(() => {});
  }, [runId, doc.doc_index]);
  useEffect(() => {
    if (!notice || notice.fading) return;
    const fade = setTimeout(() => setNotice((n) => n && { ...n, fading: true }), 2500);
    const gone = setTimeout(() => setNotice(null), 3000);
    return () => { clearTimeout(fade); clearTimeout(gone); };
  }, [notice?.text]);                                       // eslint-disable-line react-hooks/exhaustive-deps
  const done = (text) => { setSent(true); setNotice({ text, fading: false }); };
  const e = doc.vendor_email;
  const copy = async () => {
    await navigator.clipboard.writeText(`To: ${doc.vendor_email_to}\nSubject: ${e.subject}\n\n${e.body}`);
    setCopied(true); setTimeout(() => setCopied(false), 1500);
  };
  const markSent = async () => { await api.emailSent(runId, doc.doc_index, doc.vendor_email_to, e.subject); done("Marked as sent"); };
  const send = async () => {
    setErr(""); setSending(true);
    try { const r = await api.sendEmail(runId, doc.doc_index); done(`Email sent to ${r.delivered_to}`); }
    catch (x) { if (/already sent/i.test(x.message)) setSent(true); else setErr(x.message); }
    finally { setSending(false); }
  };
  return (
    <div className="mt-6">
      <div className="mb-2 flex items-center gap-2 text-sm font-bold"><Mail size={15} className="text-[#a99ff7]" /> Email to vendor</div>
      <div className="rounded-xl bg-white text-ink">
        <div className="border-b border-line px-4 py-2.5 text-[13px]">
          <div><span className="text-muted">To </span>{doc.vendor_email_to}</div>
          <div><span className="text-muted">Subject </span><span className="font-semibold">{e.subject}</span></div>
        </div>
        <pre className="max-h-64 overflow-y-auto whitespace-pre-wrap px-4 py-3 font-sans text-[13px] leading-relaxed">{e.body}</pre>
      </div>
      <div className="mt-2 flex gap-2">
        <button className="btn-dark flex-1" onClick={copy}>{copied ? <Check size={15} /> : <Copy size={15} />}{copied ? "Copied" : "Copy"}</button>
        {!sent && (mail?.send ? (
          <button className="btn-primary flex-1" onClick={send} disabled={sending}>
            {sending ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
            {sending ? "Sending…" : "Send email"}
          </button>
        ) : (
          <button className="btn-primary flex-1" onClick={markSent}>Mark as sent</button>
        ))}
      </div>
      {notice && (
        <div role="status" className={`mt-2 flex items-center gap-2 rounded-lg bg-emerald-500/15 px-3 py-2 text-sm font-semibold text-emerald-300 transition-opacity duration-500 ${notice.fading ? "opacity-0" : "opacity-100"}`}>
          <Check size={15} /> {notice.text}
        </div>
      )}
      {err && <p className="mt-1.5 text-xs text-rose-300">{err}</p>}
      <p className="mt-1.5 text-xs text-white/40">
        Address from the vendor master, never from the invoice.
        {mail?.send && ` Demo: delivered to ${mail.to} instead of the vendor.`}
      </p>
    </div>
  );
}

const PO_PROBLEMS = ["PO_NOT_FOUND", "PO_VENDOR_MISMATCH", "PO_CLOSED", "PO_NOT_IDENTIFIED", "PO_AMBIGUOUS"];

// Held because its PO couldn't be identified: the reviewer picks one of the vendor's open POs, with a reason,
// and every check runs again with it. The person chooses the PO; the rules still decide whether it fits.
function LinkPO({ inv, onChanged }) {
  const [data, setData] = useState(null);
  const [po, setPo] = useState("");
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.poCandidates(inv.invoice_id).then((d) => { setData(d); setPo(d.candidates[0]?.po_number || ""); }).catch((x) => setErr(x.message));
  }, [inv.invoice_id]);
  if (!data) return err ? <p className="mt-1.5 text-xs text-rose-300">{err}</p> : null;
  const link = async () => {
    setErr(""); setBusy(true);
    try { await api.linkPo(inv.invoice_id, po, note); onChanged?.(); }
    catch (x) { setErr(x.message); setBusy(false); }
  };
  const chosen = data.candidates.find((c) => c.po_number === po);
  return (
    <div className="mt-6 rounded-xl border border-white/10 bg-white/[0.03] p-4">
      <div className="text-sm font-bold">Link a PO</div>
      <p className="mt-0.5 text-xs text-white/50">
        {data.quoted ? `The invoice quotes ${data.quoted.replaceAll(";", ", ")}. ` : "The invoice quotes no PO. "}
        Pick the right one of this vendor's open POs. Every check runs again with it.
      </p>
      {data.candidates.length === 0 ? (
        <p className="mt-3 text-sm text-amber-300">This vendor has no open PO with money left. Ask procurement to raise one, then link it here.</p>
      ) : (
        <>
          <select value={po} onChange={(e) => setPo(e.target.value)} aria-label="PO to link"
            className="mt-3 w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white outline-none focus:border-brand">
            {data.candidates.map((c) => (
              <option key={c.po_number} value={c.po_number} className="text-ink">
                {c.po_number} · {c.description} · {inr(c.remaining)} left{c.fits ? "" : " (not enough)"}
              </option>
            ))}
          </select>
          {chosen && (
            <p className={`mt-1.5 text-xs ${chosen.fits && !chosen.dated_after_invoice ? "text-white/50" : "text-amber-300"}`}>
              {chosen.fits ? `${inr(chosen.remaining)} left covers this invoice (${inr(data.total)}).` : `Only ${inr(chosen.remaining)} left for a ${inr(data.total)} invoice: it will stay on hold.`}
              {chosen.dated_after_invoice ? " This PO is dated after the invoice." : ""}
              {chosen.lines?.length ? ` For: ${chosen.lines.join(", ")}.` : ""}
            </p>
          )}
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why this PO (kept in the record)"
            className="mt-2 w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder:text-white/35 outline-none focus:border-brand" />
          <button className="btn-primary mt-2 w-full" disabled={busy || !po} onClick={link}>
            {busy ? <><Loader2 size={15} className="animate-spin" /> Checking again…</> : "Link PO and check again"}
          </button>
        </>
      )}
      {err && <p className="mt-1.5 text-xs text-rose-300">{err}</p>}
    </div>
  );
}

const BY_PERSON = { approve: "Approved by a reviewer", reject: "Rejected by a reviewer", hold: "Put on hold by a reviewer" };
const field = "w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder:text-white/35 outline-none focus:border-brand";

// What a person can do now, from the invoice's current status (which may differ from what the checks decided):
// a held invoice is approved or rejected (or gets a PO linked); an approved one can still be stopped, put on hold
// or rejected, when something the checks can't see is wrong. A rejected one stays rejected: the vendor sends a
// corrected invoice or a credit note.
function Review({ inv, doc, onChanged }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  if (!inv || inv.document_type !== "invoice") return null;
  const linkable = inv.status === "NEEDS_REVIEW" && (doc.codes || []).some((c) => PO_PROBLEMS.includes(c));
  const blocked = inv.vendor_status === "BLOCKED";
  // On an invoice the checks approved, Approve is a person signing it off (once); hold and reject stay possible.
  const signedOff = inv.status === "APPROVED" && inv.review_action === "approve";
  const act = async (action) => {
    setErr(""); setBusy(true);
    try { await api.review(inv.invoice_id, action, note); onChanged?.(); }
    catch (x) { setErr(x.message); setBusy(false); }
  };
  const last = inv.review_action === "link_po"
    ? <>{inv.review_note}. The checks ran again with it and decided: <Pill dark status={inv.status} /></>
    : BY_PERSON[inv.review_action] ? <><b>{BY_PERSON[inv.review_action]}:</b> <span className="text-white/60">{inv.review_note}</span></> : null;
  const record = last && <div className="mt-6 rounded-xl bg-white/5 px-4 py-3 text-sm">{last}</div>;
  const reason = <input value={note} onChange={(e) => setNote(e.target.value)} className={field}
    placeholder={inv.status === "APPROVED" && !signedOff ? "Reason (needed to hold or reject; optional to approve)" : "Reason (kept in the record)"} />;

  // The same three buttons on every invoice; what isn't possible from the current status is greyed out.
  const can = { APPROVED: signedOff ? ["hold", "reject"] : ["approve", "hold", "reject"], NEEDS_REVIEW: ["approve", "hold", "reject"] }[inv.status] || [];
  const why = {
    APPROVED: signedOff
      ? "Signed off. You can still hold or reject it if something the checks can't see is wrong; its PO budget is released."
      : "Every check passed. Approve to sign it off, or hold or reject it if something the checks can't see is wrong (goods not received, work disputed, a fraud warning).",
    NEEDS_REVIEW: blocked ? `This vendor has since been blocked (${inv.vendor_status_reason}). It can only be rejected until the vendor is unblocked.`
      : "Approve or reject it, or press Hold to keep it on hold with a reason (e.g. waiting for the GRN or the vendor's reply).",
    REJECTED: "Rejected invoices stay rejected: the checks reject only hard errors (maths, tax, blocked vendor, duplicate), so the vendor sends a corrected invoice or a credit note.",
  }[inv.status];
  const btn = (action, label, cls) => (
    <button className={`${cls} flex-1`} disabled={busy || !can.includes(action) || (action === "approve" && blocked)} onClick={() => act(action)}
      title={can.includes(action) ? undefined : action === "approve" && signedOff ? "Already approved by a reviewer" : `Not possible while the invoice is ${inv.status.toLowerCase().replace("_", " ")}`}>
      {action === "approve" && signedOff ? "Approved ✓" : label}</button>
  );
  return (
    <>
    {record}
    {linkable && <LinkPO inv={inv} onChanged={onChanged} />}
    <div className="mt-6">
      <div className="mb-2 text-sm font-bold">{linkable ? "Or decide without a PO" : "Your decision"}</div>
      {why && <p className={`mb-2 rounded-lg px-3 py-2 text-xs ${blocked && inv.status === "NEEDS_REVIEW" ? "bg-rose-400/15 text-rose-200" : "bg-white/5 text-white/55"}`}>{why}</p>}
      {can.length > 0 && reason}
      <div className="mt-2 flex gap-2">
        {btn("approve", "Approve", "btn-primary")}
        {btn("hold", "Hold", "btn-dark")}
        {btn("reject", "Reject", "btn-dark")}
      </div>
      {err && <p className="mt-1.5 text-xs text-rose-300">{err}</p>}
    </div>
    </>
  );
}

export default function DecisionCard({ runId, doc, multi, onChanged }) {
  const [inv, setInv] = useState(null);                // the invoice as it stands now (a person may have changed it)
  useEffect(() => {
    if (!doc.vendor_id) return;
    api.documents().then((all) => setInv(all.find((x) => x.run_id === runId && x.doc_index === doc.doc_index) || null)).catch(() => {});
  }, [runId, doc.doc_index, doc.vendor_id]);
  const problems = (doc.codes || []).filter((c) => codeSeverity(c) !== "info");
  const now = inv?.status && DECISION[inv.status] ? inv.status : doc.decision;
  const d = DECISION[now] || {};
  const overridden = now !== doc.decision;
  const review = !!doc.vendor_id;
  const poProblem = (doc.codes || []).some((c) => PO_PROBLEMS.includes(c));
  const linked = (doc.stages || []).find((x) => x.stage === "po_link")?.data;
  return (
    <div className={multi ? "mb-8 border-b border-white/10 pb-8 last:mb-0 last:border-0 last:pb-0" : ""}>
      <div className="flex items-center gap-2">
        <span className={`h-2.5 w-2.5 rounded-full ${d.dot}`} />
        <span className="text-xl font-extrabold">{now === "NEEDS_REVIEW" ? "Needs review" : d.label}</span>
        {overridden && <span className="text-xs text-white/50">by a reviewer · the checks said {DECISION[doc.decision]?.label.toLowerCase()}</span>}
        {doc.expected && (
          <span className={`ml-auto text-xs font-semibold ${doc.expected === doc.decision ? "text-emerald-300" : "text-rose-300"}`}>
            {doc.expected === doc.decision ? "✓ expected result" : `expected ${DECISION[doc.expected]?.label.toLowerCase()}`}
          </span>
        )}
      </div>
      <div className="mt-1 text-sm text-white/60">
        {multi ? `${doc.document_type === "credit_note" ? "Credit note" : "Invoice"} ${doc.invoice_number} · ` : ""}{doc.vendor_name}
      </div>
      <div className="mt-4 rounded-xl bg-white/5 px-4 py-3">
        <div className="text-xs font-bold uppercase tracking-wider text-white/45">Amount</div>
        <div className="num mt-0.5 text-2xl font-extrabold">{inr(doc.total)}</div>
      </div>

      <div className="mt-6 text-xs font-bold uppercase tracking-wider text-white/45">{overridden ? "What the checks found" : "Why"}</div>
      <p className="mt-1.5 text-[14px] leading-relaxed text-white/90">{doc.explanation}</p>
      {doc.explanation_source === "ai" && <p className="mt-1.5 flex items-center gap-1.5 text-xs text-[#a99ff7]"><Sparkles size={12} /> Written by AI, every figure checked</p>}

      {!overridden && <>
        <div className="mt-6 text-xs font-bold uppercase tracking-wider text-white/45">Next step</div>
        <p className="mt-1.5 text-[14px] leading-relaxed text-white/90">{doc.next_action}</p>
      </>}

      {problems.length > 0 && (
        <>
          <div className="mt-6 text-xs font-bold uppercase tracking-wider text-white/45">Issues found</div>
          <ul className="mt-2 space-y-2">{problems.map((c) => <li key={c} className="rounded-lg bg-white/5 px-3 py-2"><Issue dark code={c} /></li>)}</ul>
        </>
      )}

      {linked && (
        <div className="mt-6 rounded-xl bg-white/5 px-4 py-3 text-sm">
          <div className="font-semibold">PO linked by a reviewer</div>
          <div className="mt-0.5 text-white/60">{linked.reviewer} linked {linked.po_number}: {linked.note}. Held before because: {(linked.previous_codes || []).filter((c) => codeSeverity(c) !== "info").map(codeText).join(", ") || "its PO was not identified"}. Every check then ran again with this PO.</div>
        </div>
      )}
      {/* For a PO problem, linking the right PO comes before writing to the vendor */}
      {review && poProblem && <Review inv={inv} doc={doc} onChanged={onChanged} />}
      {doc.vendor_email && <VendorEmail runId={runId} doc={doc} />}
      {review && !poProblem && <Review inv={inv} doc={doc} onChanged={onChanged} />}
    </div>
  );
}
