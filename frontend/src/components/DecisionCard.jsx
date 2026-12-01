import { useEffect, useState } from "react";
import { Check, Copy, Loader2, Mail, Send, Sparkles } from "lucide-react";
import { api } from "../api";
import { DECISION, codeSeverity, inr } from "../format";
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

function Review({ runId, doc }) {
  const [inv, setInv] = useState(null);
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  useEffect(() => {
    api.documents().then((all) => setInv(all.find((d) => d.run_id === runId && d.doc_index === doc.doc_index)));
  }, [runId, doc.doc_index]);
  if (!inv) return null;
  if (inv.status !== "NEEDS_REVIEW") {
    return <div className="mt-6 rounded-xl bg-white/5 px-4 py-3 text-sm">You decided: <Pill dark status={inv.status} /> <span className="text-white/60">{inv.review_note}</span></div>;
  }
  const act = async (action) => {
    setErr("");
    try { setInv({ ...(await api.review(inv.invoice_id, action, note)), review_note: note }); }
    catch (x) { setErr(x.message); }
  };
  return (
    <div className="mt-6">
      <div className="mb-2 text-sm font-bold">Your decision</div>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Reason (kept in the record)"
        className="w-full rounded-lg border border-white/10 bg-white/5 px-3 py-2 text-sm text-white placeholder:text-white/35 outline-none focus:border-brand" />
      <div className="mt-2 flex gap-2">
        <button className="btn-dark flex-1" onClick={() => act("reject")}>Reject</button>
        <button className="btn-primary flex-1" onClick={() => act("approve")}>Approve</button>
      </div>
      {err && <p className="mt-1.5 text-xs text-rose-300">{err}</p>}
    </div>
  );
}

export default function DecisionCard({ runId, doc, multi }) {
  const problems = (doc.codes || []).filter((c) => codeSeverity(c) !== "info");
  const d = DECISION[doc.decision] || {};
  return (
    <div className={multi ? "mb-8 border-b border-white/10 pb-8 last:mb-0 last:border-0 last:pb-0" : ""}>
      <div className="flex items-center gap-2">
        <span className={`h-2.5 w-2.5 rounded-full ${d.dot}`} />
        <span className="text-xl font-extrabold">{doc.decision === "NEEDS_REVIEW" ? "Needs review" : d.label}</span>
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

      <div className="mt-6 text-xs font-bold uppercase tracking-wider text-white/45">Why</div>
      <p className="mt-1.5 text-[14px] leading-relaxed text-white/90">{doc.explanation}</p>
      {doc.explanation_source === "ai" && <p className="mt-1.5 flex items-center gap-1.5 text-xs text-[#a99ff7]"><Sparkles size={12} /> Written by AI, every figure checked</p>}

      <div className="mt-6 text-xs font-bold uppercase tracking-wider text-white/45">Next step</div>
      <p className="mt-1.5 text-[14px] leading-relaxed text-white/90">{doc.next_action}</p>

      {problems.length > 0 && (
        <>
          <div className="mt-6 text-xs font-bold uppercase tracking-wider text-white/45">Issues found</div>
          <ul className="mt-2 space-y-2">{problems.map((c) => <li key={c} className="rounded-lg bg-white/5 px-3 py-2"><Issue dark code={c} /></li>)}</ul>
        </>
      )}

      {doc.vendor_email && <VendorEmail runId={runId} doc={doc} />}
      {doc.decision === "NEEDS_REVIEW" && doc.vendor_id && <Review runId={runId} doc={doc} />}
    </div>
  );
}
