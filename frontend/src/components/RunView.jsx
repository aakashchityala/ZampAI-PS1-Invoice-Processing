import { useEffect, useReducer, useState } from "react";
import { ArrowLeft, FileText, Loader2, ShieldAlert } from "lucide-react";
import { api } from "../api";
import { DECISION, DOC_STAGES, FILE_STAGES, STAGE_LABEL, codeText, inr, issues, ms } from "../format";
import DecisionCard from "./DecisionCard";
import StageDetails, { Extracted } from "./StageDetails";
import { Mark, Pill } from "./ui";

const init = { fileStages: {}, docs: {}, docTypes: [], meta: null, finished: false, error: null, replayed: false, log: [],
  base: null, started: {} };

function reducer(s0, e) {
  // `now` is the run's age when the server sent this event: base = when the run started, in this browser's
  // clock. Elapsed times then stay true after leaving and coming back.
  const s = typeof e.now === "number" ? { ...s0, base: Date.now() - e.now * 1000 } : s0;
  switch (e.type) {
    case "stage_started": return { ...s, started: { ...s.started, [`${e.doc_index}:${e.stage}`]: e.t } };
    case "reset": return init;
    case "run_started": return { ...s, meta: e };
    case "replayed": return { ...s, replayed: true };
    case "log": return { ...s, log: [...s.log, e.message] };
    case "stage": {
      if (e.doc_index === 0) {
        const next = { ...s, fileStages: { ...s.fileStages, [e.stage]: e } };
        if (e.stage === "extraction" && e.data?.documents) next.docTypes = e.data.documents.map((d) => d.document_type);
        return next;
      }
      const d = s.docs[e.doc_index] || {};
      return { ...s, docs: { ...s.docs, [e.doc_index]: { ...d, [e.stage]: e } } };
    }
    case "full": {
      const r = e.run;
      return {
        ...s, finished: true, run: r, meta: { file_name: r.file_name, mode: r.mode },
        fileStages: Object.fromEntries(r.file_stages.map((x) => [x.stage, x])),
        docTypes: r.documents.map((d) => d.document_type),
        docs: Object.fromEntries(r.documents.map((d) => [d.doc_index, Object.fromEntries(d.stages.map((x) => [x.stage, x]))])),
      };
    }
    case "error": return { ...s, error: e.message };
    default: return s;
  }
}

const HAS_DETAILS = new Set(["extraction", "reconciliation", "po_match", "security", "explanation", "intake", "vendor", "credit_note"]);

function Elapsed({ since }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 1000); return () => clearInterval(t); }, []);
  return <span className="num"> {Math.max(0, Math.round((Date.now() - since) / 1000))} s</span>;
}

function Step({ name, stage, running, since }) {
  const [open, setOpen] = useState(false);
  const status = stage ? (stage.skipped ? "skip" : stage.status) : running ? "running" : "pending";
  const expandable = stage && !stage.skipped && name !== "decision" && ((stage.findings?.length || 0) > 0 || HAS_DETAILS.has(name));
  const summary = name === "decision" && stage?.data?.decision
    ? [DECISION[stage.data.decision]?.label, issues(stage.data.codes).map(codeText).join("; ")].filter(Boolean).join(": ")
    : stage?.summary;
  const tone = status === "fail" ? "text-rose-300" : status === "warn" ? "text-amber-300" : "text-white/55";
  return (
    <li className="relative pb-4 pl-10 last:pb-0">
      <span className="absolute left-0 top-0"><Mark status={status} /></span>
      <div className="flex items-baseline gap-2">
        <span className={`font-bold ${status === "pending" ? "text-white/35" : "text-white"}`}>{STAGE_LABEL[name] || name}</span>
        <span className="ml-auto text-xs text-white/35 num">{stage ? ms(stage.ms) : ""}</span>
      </div>
      {(stage || running) && <div className={`text-[13px] ${tone}`}>{stage ? summary : <>Working on it…{since ? <Elapsed since={since} /> : null}</>}</div>}
      {expandable && (
        <button className="mt-0.5 text-[13px] font-semibold text-[#a99ff7] hover:underline" onClick={() => setOpen(!open)}>{open ? "Hide details" : "Show details"}</button>
      )}
      {open && stage && <div className="mt-2 rounded-xl bg-panel-2 p-3"><StageDetails stage={stage} /></div>}
    </li>
  );
}

function Steps({ names, stages, active, base, started = {}, idx = 0 }) {
  const firstMissing = names.findIndex((n) => !stages[n]);
  const since = (n) => (base != null && started[`${idx}:${n}`] != null ? base + started[`${idx}:${n}`] * 1000 : null);
  return (
    <ol className="relative before:absolute before:bottom-3 before:left-3 before:top-3 before:w-px before:bg-white/10">
      {names.map((n, i) => <Step key={n} name={n} stage={stages[n]} running={active && i === firstMissing} since={since(n)} />)}
    </ol>
  );
}

export default function RunView({ runId, live, onFinished, onBack }) {
  const [s, dispatch] = useReducer(reducer, init);
  const [tab, setTab] = useState(live ? "steps" : "result");
  const [reload, setReload] = useState(0);           // bumped after a reviewer links a PO: show the re-checked run

  useEffect(() => {
    dispatch({ type: "reset" });
    setTab(live ? "steps" : "result");
    if (!runId) return;
    const loadFull = () => api.run(runId).then((run) => { dispatch({ type: "full", run }); setTab("result"); onFinished?.(run); })
      .catch((x) => dispatch({ type: "error", message: x.message }));
    if (!live || reload) { loadFull(); return; }
    return api.events(runId, dispatch, (broken) => (broken ? setTimeout(loadFull, 500) : loadFull()));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId, live, reload]);

  const active = !s.finished && !s.error;
  const run = s.run;
  const docTypes = s.docTypes;
  const fileDone = FILE_STAGES.every((n) => s.fileStages[n]);
  const currentDoc = docTypes.findIndex((t, i) => (DOC_STAGES[t] || DOC_STAGES.invoice).some((n) => !(s.docs[i + 1] || {})[n])) + 1;
  const extracted = s.fileStages.extraction?.data?.documents || [];
  const first = run?.documents?.[0] || extracted[0];
  const title = first?.invoice_number ? `${run?.documents?.length > 1 ? "Documents" : first.document_type === "credit_note" ? "Credit note" : "Invoice"} ${run?.documents?.length > 1 ? run.documents.map((d) => d.invoice_number).join(" + ") : first.invoice_number}` : s.meta?.file_name || "Opening…";
  const vendor = run?.documents?.[0]?.vendor_name || extracted[0]?.vendor_name;

  return (
    <div className="-mx-4 -my-6 flex min-h-[calc(100vh-61px)] flex-col sm:-mx-6 md:-mx-8 lg:flex-row">
      <div className="min-w-0 flex-1 px-4 py-6 sm:px-6 md:px-8">
        <div className="flex flex-wrap items-center gap-3">
          <button onClick={onBack} className="flex h-9 w-9 items-center justify-center rounded-lg border border-line bg-white text-muted hover:text-ink" aria-label="Back to invoices"><ArrowLeft size={17} /></button>
          <div className="min-w-0">
            <h2 className="break-words text-xl font-extrabold">{title}</h2>
            <div className="text-sm text-muted">{vendor ? <>Vendor: <span className="font-semibold text-ink">{vendor}</span></> : s.meta?.file_name}</div>
          </div>
          <div className="ml-auto flex items-center gap-2">
            {run?.documents?.map((d) => <Pill key={d.doc_index} status={d.status_now || d.decision} big />)}
            {active && <span className="flex items-center gap-2 rounded-full bg-brand-soft px-3 py-1 text-sm font-semibold text-brand"><Loader2 size={14} className="animate-spin" /> Processing{s.base != null && <Elapsed since={s.base} />}</span>}
          </div>
        </div>
        {run?.documents?.some((d) => d.security_hold) && (
          <div className="mt-4 flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            <ShieldAlert size={17} className="mt-0.5 shrink-0" /> This PDF contains hidden text telling automated systems to approve it. The text was ignored, and the invoice is on security hold.
          </div>
        )}
        {s.error && <p className="mt-4 rounded-xl bg-rose-50 px-4 py-3 text-rose-700">{s.error}</p>}

        <div className="mt-5 overflow-hidden rounded-2xl border border-line bg-white shadow-[0_2px_12px_rgba(31,32,51,0.05)]">
          {run ? (
            <iframe title="Invoice PDF" src={api.pdfUrl(run.run_id) + "#toolbar=0&navpanes=0&view=FitH"} className="h-[calc(100vh-220px)] min-h-[520px] w-full" />
          ) : (
            <div className="flex h-[calc(100vh-220px)] min-h-[520px] flex-col items-center justify-center gap-3 text-muted">
              <FileText size={40} className="text-faint" />
              <div className="font-semibold">{s.meta?.file_name || "Opening the file"}</div>
              <div className="text-sm">The document appears here once it has been read.</div>
            </div>
          )}
        </div>
        <div className="mt-3 text-xs text-muted">
          {[s.meta?.mode === "vision" ? "Scanned PDF, read as an image" : s.meta?.mode === "text" ? "Digital PDF, read from its text" : null,
            run && `processed in ${run.seconds} s`, s.replayed && "this file was already processed, showing the earlier result"].filter(Boolean).join(" · ")}
        </div>
      </div>

      <aside className="w-full shrink-0 bg-panel text-white lg:sticky lg:top-[61px] lg:h-[calc(100vh-61px)] lg:w-[500px] lg:overflow-y-auto">
        <div className="sticky top-0 z-10 bg-panel px-6 pt-5">
          <div className="flex gap-1 rounded-xl bg-white/5 p-1">
            {[["result", "Result"], ["steps", "Steps"], ["extracted", "Extracted"]].map(([k, l]) => (
              <button key={k} onClick={() => setTab(k)} disabled={k === "result" && !run}
                className={`flex-1 rounded-lg py-1.5 text-sm font-bold transition disabled:opacity-40 ${tab === k ? "bg-brand text-white" : "text-white/60 hover:text-white"}`}>{l}</button>
            ))}
          </div>
        </div>
        <div className="px-6 py-5">
          {tab === "result" && run && run.documents.map((d) => <DecisionCard key={`${d.doc_index}-${reload}`} runId={run.run_id} doc={d} multi={run.documents.length > 1} onChanged={() => setReload((r) => r + 1)} />)}

          {tab === "steps" && (
            <div className="space-y-6">
              <Steps names={FILE_STAGES} stages={s.fileStages} active={active} base={s.base} started={s.started} />
              {docTypes.map((t, i) => {
                const idx = i + 1;
                const base = DOC_STAGES[t] || DOC_STAGES.invoice;
                // a PO a reviewer linked shows as its own step, just before the PO check it fed
                const names = (s.docs[idx] || {}).po_link ? base.flatMap((n) => (n === "po_match" ? ["po_link", n] : [n])) : base;
                return (
                  <div key={idx}>
                    <div className="mb-3 text-xs font-bold uppercase tracking-wider text-white/45">
                      {t === "credit_note" ? "Credit note" : "Invoice"} {extracted[i]?.invoice_number}
                    </div>
                    <Steps names={names} stages={s.docs[idx] || {}} active={active && fileDone && idx === currentDoc} base={s.base} started={s.started} idx={idx} />
                  </div>
                );
              })}
              {s.log.length > 0 && active && <p className="text-xs text-white/40">{s.log[s.log.length - 1]}</p>}
            </div>
          )}

          {tab === "extracted" && (extracted.length ? <Extracted docs={extracted} cached={s.fileStages.extraction?.data?.cached} /> :
            <p className="text-sm text-white/50">{active ? "The AI is reading the document…" : "Nothing extracted."}</p>)}
        </div>
      </aside>
    </div>
  );
}

