import { useEffect, useRef, useState } from "react";
import { FileText, ScanLine, Upload } from "lucide-react";
import { api } from "../api";
import { inr } from "../format";
import RunView from "./RunView";
import { Pill } from "./ui";

function UploadCard({ onFile, busy }) {
  const ref = useRef();
  const [over, setOver] = useState(false);
  return (
    <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) onFile(f); }}
      className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition ${over ? "border-brand bg-brand-soft" : "border-brand/30 bg-white"}`}>
      <span className="flex h-12 w-12 items-center justify-center rounded-xl bg-brand-soft text-brand"><Upload size={22} /></span>
      <div className="mt-3 text-base font-bold">Drop an invoice here</div>
      <div className="mt-1 text-sm text-muted">PDF, digital or scanned, up to 15 MB</div>
      <button className="btn-primary mt-4" disabled={busy} onClick={() => ref.current.click()}>Choose a file</button>
      <input ref={ref} type="file" accept="application/pdf" className="hidden" onChange={(e) => e.target.files[0] && onFile(e.target.files[0])} />
    </div>
  );
}

function SampleCard({ x, onPick, busy }) {
  return (
    <button disabled={busy} onClick={() => onPick(x.file)}
      className="card flex flex-col p-4 text-left transition hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-[0_6px_20px_rgba(108,92,231,0.10)] disabled:opacity-50">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-page text-muted">{x.scanned ? <ScanLine size={17} /> : <FileText size={17} />}</span>
        <div className="min-w-0 flex-1">
          <div className="truncate font-bold">{x.vendor}</div>
          <div className="text-xs text-muted">{x.number}</div>
        </div>
        <div className="num text-sm font-bold">{inr(x.total)}</div>
      </div>
      <p className="mt-3 line-clamp-2 text-[13px] text-muted">{x.scenario}</p>
      <div className="mt-3 flex gap-1.5">{x.expected.split(";").map((e, i) => <Pill key={i} status={e} />)}</div>
    </button>
  );
}

export default function ProcessPage({ openRun, onChange }) {
  const [runId, setRunId] = useState(openRun?.id || null);
  const [live, setLive] = useState(!!openRun?.live);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [list, setList] = useState([]);
  useEffect(() => { api.samples().then(setList).catch(() => setList([])); }, []);
  useEffect(() => { if (openRun) { setRunId(openRun.id); setLive(!!openRun.live); } }, [openRun]);

  const start = async (fn) => {
    setErr(""); setBusy(true);
    try { const r = await fn(); setLive(true); setRunId(r.run_id); }
    catch (x) { setErr(x.message); setBusy(false); }
  };

  if (runId) {
    return <RunView runId={runId} live={live} onBack={() => { setRunId(null); setBusy(false); window.location.hash = "#/process"; }}
      onFinished={() => { setBusy(false); onChange?.(); }} />;
  }

  return (
    <div className="space-y-8">
      <div className="grid gap-6 lg:grid-cols-[360px_minmax(0,1fr)]">
        <UploadCard busy={busy} onFile={(f) => start(() => api.upload(f))} />
        <div className="card flex flex-col justify-center p-6">
          <h2 className="text-lg font-extrabold">From PDF to a decision, with the reasons</h2>
          <p className="mt-2 max-w-2xl text-muted">Each invoice is checked for hidden text, read by AI, then matched against the vendor master, earlier invoices and purchase orders. Fixed rules make the decision; you see every step and the evidence behind it.</p>
          {err && <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{err}</p>}
        </div>
      </div>

      {[["headline", "Demo invoices", "Six cases, each testing something specific"],
        ["regression", "More test cases", "R1, R2 and R3 bill the same PO in three parts: run them in order"]].map(([g, title, sub]) => (
        <section key={g}>
          <div className="mb-3 flex flex-wrap items-baseline gap-x-3">
            <h2 className="text-base font-extrabold">{title}</h2>
            <span className="text-sm text-muted">{sub}</span>
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {list.filter((x) => x.group === g).map((x) => <SampleCard key={x.file} x={x} busy={busy} onPick={(f) => start(() => api.startSample(f))} />)}
          </div>
        </section>
      ))}
    </div>
  );
}
