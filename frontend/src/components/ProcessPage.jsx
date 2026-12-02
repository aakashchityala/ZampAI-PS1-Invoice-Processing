import { useEffect, useRef, useState } from "react";
import { Upload } from "lucide-react";
import { api } from "../api";
import RunView from "./RunView";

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

// The run on screen lives in App (`current`), not here, so it survives switching to another tab and back:
// coming back to a run still processing reconnects to its live stream, which replays every stage so far.
export default function ProcessPage({ current, setCurrent, onChange }) {
  const runId = current?.id || null;
  // Fixed per run: flipping it when the run finishes would make RunView reload and jump tabs.
  const [live, setLive] = useState(!!current?.live);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { setLive(!!current?.live); }, [runId]);           // eslint-disable-line react-hooks/exhaustive-deps

  const start = async (fn) => {
    setErr(""); setBusy(true);
    try { const r = await fn(); setCurrent({ id: r.run_id, live: true }); }
    catch (x) { setErr(x.message); }
    finally { setBusy(false); }
  };

  if (runId) {
    return <RunView runId={runId} live={live} onBack={() => { setCurrent(null); window.location.hash = "#/process"; }}
      onFinished={() => { setCurrent((c) => (c?.id === runId ? { ...c, live: false } : c)); onChange?.(); }} />;
  }

  return (
    <div className="space-y-8">
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[360px_minmax(0,1fr)]">
        <UploadCard busy={busy} onFile={(f) => start(() => api.upload(f))} />
        <div className="card flex flex-col justify-center p-6">
          <h2 className="text-lg font-extrabold">From PDF to a decision, with the reasons</h2>
          <p className="mt-2 max-w-2xl text-muted">Each invoice is checked for hidden text, read by AI, then matched against the vendor master, earlier invoices and purchase orders. Fixed rules make the decision; you see every step and the evidence behind it.</p>
          {err && <p className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-700">{err}</p>}
        </div>
      </div>
    </div>
  );
}
