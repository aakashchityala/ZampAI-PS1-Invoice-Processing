import { useEffect, useState } from "react";
import { ClipboardList, Inbox, LayoutDashboard, RotateCcw } from "lucide-react";
import { api } from "./api";
import Dashboard from "./components/Dashboard";
import ProcessPage from "./components/ProcessPage";
import PurchaseOrders from "./components/PurchaseOrders";

const NAV = [
  ["process", "Invoices", Inbox],
  ["dashboard", "Dashboard", LayoutDashboard],
  ["pos", "Purchase orders", ClipboardList],
];
const TITLES = { process: "Invoices", dashboard: "Dashboard", pos: "Purchase orders" };

function readHash() {
  const [tab, run] = window.location.hash.replace("#/", "").split("/");
  return { tab: NAV.some(([t]) => t === tab) ? tab : "process", run };
}

const modelName = (h) => {
  if (!h) return "";
  if (!h.ok) return "Server offline";
  if (h.provider === "replay") return "Offline mode";
  const m = (h.model || "").replace("claude-", "").replace(/-(\d+)-(\d+)$/, " $1.$2");
  return `Claude ${m.charAt(0).toUpperCase()}${m.slice(1)}`;
};

export default function App() {
  const [{ tab, run }, setRoute] = useState(readHash());
  const [health, setHealth] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  const [openRun, setOpenRun] = useState(run ? { id: run, live: false } : null);
  const [waiting, setWaiting] = useState(0);

  useEffect(() => {
    const on = () => setRoute(readHash());
    window.addEventListener("hashchange", on);
    api.health().then(setHealth).catch(() => setHealth({ ok: false }));
    return () => window.removeEventListener("hashchange", on);
  }, []);
  useEffect(() => {
    api.documents().then((d) => setWaiting(d.filter((x) => x.status === "NEEDS_REVIEW" && x.source === "pipeline").length)).catch(() => {});
  }, [refreshKey]);

  const go = (t, r) => { window.location.hash = `#/${t}${r ? `/${r}` : ""}`; };
  const openFromDashboard = (id) => { setOpenRun({ id, live: false, at: Date.now() }); go("process", id); };
  const reset = async () => {
    if (!confirm("Start over? This clears processed invoices and restores the original PO balances.")) return;
    await api.reset(); setOpenRun({ id: null, at: Date.now() }); setRefreshKey((k) => k + 1); go("process");
  };

  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-white md:flex">
        <div className="flex items-center gap-3 px-6 py-6">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand text-white">
            <svg viewBox="0 0 32 32" className="h-5 w-5"><path d="M9 9h14M9 16h14M9 23h8" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" /></svg>
          </span>
          <div className="leading-tight">
            <div className="text-[17px] font-extrabold">Invoice Agent</div>
            <div className="text-xs text-muted">Accounts payable</div>
          </div>
        </div>
        <div className="mx-6 border-t border-line" />
        <div className="px-6 pb-2 pt-5 text-xs font-semibold text-faint">Menu</div>
        <nav className="flex flex-col">
          {NAV.map(([t, label, Icon]) => {
            const active = tab === t;
            return (
              <button key={t} onClick={() => go(t)}
                className={`relative flex items-center gap-3.5 px-6 py-3 text-left text-[15px] font-semibold transition ${active ? "bg-brand-soft/60 text-brand" : "text-ink/80 hover:bg-page hover:text-ink"}`}>
                {active && <span className="absolute inset-y-0 left-0 w-1 rounded-r bg-brand" />}
                <Icon size={19} className={active ? "text-brand" : "text-faint"} />
                {label}
                {t === "dashboard" && waiting > 0 && (
                  <span className="ml-auto rounded-full bg-rose-50 px-2 py-0.5 text-xs font-bold text-rose-500" title="Invoices waiting for review">{waiting}</span>
                )}
              </button>
            );
          })}
        </nav>
        <div className="mt-auto px-6 pb-6">
          <div className="border-t border-line pt-5">
            <div className="flex items-center gap-2 text-[15px] font-bold"><span className="h-2 w-2 rounded-full bg-emerald-500" /> {(health?.buyer?.name || "…").replace(/\s+(Private Limited|Pvt\.? Ltd\.?)$/i, "")}</div>
            <div className="pl-4 text-xs text-muted">{health?.buyer ? `GSTIN ${health.buyer.gstin}` : ""}</div>          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex items-center gap-4 border-b border-line bg-white/95 px-6 py-3.5 backdrop-blur md:px-8">
          <h1 className="text-lg font-extrabold">{TITLES[tab]}</h1>
          <nav className="flex gap-1 md:hidden">
            {NAV.map(([t, label]) => <button key={t} onClick={() => go(t)} className={`rounded-lg px-2 py-1 text-sm ${tab === t ? "bg-brand-soft text-brand" : "text-muted"}`}>{label}</button>)}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {health && (
              <span className={`hidden items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold sm:flex ${health.ok ? "bg-brand-soft text-brand" : "bg-rose-50 text-rose-600"}`}>
                <span className={`h-1.5 w-1.5 rounded-full ${health.ok ? "bg-brand" : "bg-rose-500"}`} /> {modelName(health)}
              </span>
            )}
            <button className="btn-plain" onClick={reset}><RotateCcw size={15} /> Reset demo</button>
          </div>
        </header>
        <main className="px-6 py-6 md:px-8">
          {tab === "process" && <ProcessPage openRun={openRun} onChange={() => setRefreshKey((k) => k + 1)} />}
          {tab === "dashboard" && <Dashboard refreshKey={refreshKey} onOpenRun={openFromDashboard} />}
          {tab === "pos" && <PurchaseOrders refreshKey={refreshKey} />}
        </main>
      </div>
    </div>
  );
}
