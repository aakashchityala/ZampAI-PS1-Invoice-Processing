const BASE = import.meta.env.VITE_API_URL || "";

async function req(path, opts = {}) {
  const r = await fetch(BASE + path, opts);
  if (!r.ok) {
    let msg = r.statusText, fields;
    try {
      const d = (await r.json()).detail;
      if (d && typeof d === "object" && !Array.isArray(d)) { msg = d.message || msg; fields = d.fields; }
      else if (typeof d === "string") msg = d;
    } catch { /* not json */ }
    throw Object.assign(new Error(msg), { fields });
  }
  return r.json();
}

const json = (body) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  health: () => req("/api/health"),
  samples: () => req("/api/samples"),
  runs: () => req("/api/runs"),
  run: (id) => req(`/api/runs/${id}`),
  documents: () => req("/api/documents"),
  stats: () => req("/api/stats"),
  pos: () => req("/api/pos"),
  vendors: () => req("/api/vendors"),
  newPo: () => req("/api/pos/new"),
  addPo: (po) => req("/api/pos", json(po)),
  closePo: (n, note) => req(`/api/pos/${encodeURIComponent(n)}/close`, json({ note })),
  reopenPo: (n, note) => req(`/api/pos/${encodeURIComponent(n)}/reopen`, json({ note })),
  deletePo: (n) => req(`/api/pos/${encodeURIComponent(n)}`, { method: "DELETE" }),
  editPo: (n, po) => req(`/api/pos/${encodeURIComponent(n)}`, { ...json(po), method: "PUT" }),
  addVendor: (v) => req("/api/vendors", json(v)),
  editVendor: (id, v) => req(`/api/vendors/${id}`, { ...json(v), method: "PUT" }),
  deleteVendor: (id) => req(`/api/vendors/${id}`, { method: "DELETE" }),
  vendorChanges: (id) => req(`/api/vendors/${id}/changes`),
  reset: () => req("/api/reset", { method: "POST" }),
  pdfUrl: (id) => `${BASE}/api/runs/${id}/pdf`,
  startSample: (sample) => { const f = new FormData(); f.append("sample", sample); return req("/api/runs", { method: "POST", body: f }); },
  upload: (file) => { const f = new FormData(); f.append("file", file); return req("/api/runs", { method: "POST", body: f }); },
  review: (invoiceId, action, note) => req(`/api/documents/${invoiceId}/review`, json({ action, note })),
  poCandidates: (invoiceId) => req(`/api/documents/${invoiceId}/po-candidates`),
  linkPo: (invoiceId, po_number, note) => req(`/api/documents/${invoiceId}/link-po`, json({ po_number, note })),
  sendEmail: (runId, i) => req(`/api/runs/${runId}/documents/${i}/send-email`, { method: "POST" }),
  emailSent: (runId, i, to_address, subject) => req(`/api/runs/${runId}/documents/${i}/email-sent`, json({ to_address, subject })),
  events: (id, onEvent, onEnd) => {
    const es = new EventSource(`${BASE}/api/runs/${id}/events`);
    es.onmessage = (m) => onEvent(JSON.parse(m.data));
    es.addEventListener("end", () => { es.close(); onEnd(); });
    es.onerror = () => { es.close(); onEnd(true); };
    return () => es.close();
  },
};
