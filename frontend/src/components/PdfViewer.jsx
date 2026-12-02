import { useEffect } from "react";
import { ExternalLink, FileText, X } from "lucide-react";
import { api } from "../api";
import { inr } from "../format";
import { Pill } from "./ui";

// The invoice's own PDF, over the dashboard, without leaving it.
export default function PdfViewer({ doc, onClose, onOpenRun }) {
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center p-3 sm:p-6">
      <div className="absolute inset-0 bg-ink/50" onClick={onClose} />
      <div className="relative flex h-full max-h-[920px] w-full max-w-4xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl" role="dialog" aria-label={`PDF of ${doc.invoice_number}`}>
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3 sm:px-5">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-soft text-brand"><FileText size={18} /></span>
          <div className="min-w-0 flex-1">
            <div className="break-words font-bold">{doc.invoice_number} <span className="font-normal text-muted">· {doc.vendor_name}</span></div>
            <div className="mt-0.5 flex flex-wrap items-center gap-2 text-sm"><Pill status={doc.status} /> <span className="num text-muted">{inr(doc.total)}</span></div>
          </div>
          <button className="btn-plain" onClick={() => { onClose(); onOpenRun(doc.run_id); }}><ExternalLink size={15} /> Full details</button>
          <button className="rounded-lg p-1.5 text-muted hover:bg-page hover:text-ink" onClick={onClose} aria-label="Close"><X size={20} /></button>
        </div>
        <iframe title={`Invoice ${doc.invoice_number}`} src={api.pdfUrl(doc.run_id) + "#toolbar=0&navpanes=0&view=FitH"} className="min-h-0 w-full flex-1 bg-page" />
      </div>
    </div>
  );
}
