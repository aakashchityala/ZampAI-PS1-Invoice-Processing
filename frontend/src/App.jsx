import { useEffect, useState } from "react";
import { Building2, ClipboardList, Inbox, LayoutDashboard, PanelLeftClose, PanelLeftOpen, RotateCcw } from "lucide-react";
import { api } from "./api";
import Dashboard from "./components/Dashboard";
import ProcessPage from "./components/ProcessPage";
import PurchaseOrders from "./components/PurchaseOrders";
import Vendors from "./components/Vendors";

const NAV = [
  ["dashboard", "Dashboard", LayoutDashboard],
  ["process", "Invoices", Inbox],
  ["pos", "Purchase orders", ClipboardList],
  ["vendors", "Vendors", Building2],
];
const TITLES = { process: "Invoices", dashboard: "Dashboard", pos: "Purchase orders", vendors: "Vendors" };

function readHash() {
  const [tab, run] = window.location.hash.replace("#/", "").split("/");
  return { tab: NAV.some(([t]) => t === tab) ? tab : "process", run };
}

// Header badge, shown only when something needs attention: [label, good?, tooltip], or null.
const aiBadge = (h) => {
  if (!h.ok) return ["Server offline", false, "The app can't reach its server"];
  if (h.provider === "replay") return ["Offline mode", true, "No AI calls: test invoices are read from the answer key"];
  const a = h.ai || {};
  if (a.state === "down") return ["AI unavailable", false, `${a.reason}. Uploads will fail until this is fixed.`];
  return null;                                     // AI working (or still being checked): nothing to show
};

export default function App() {
  const [{ tab, run }, setRoute] = useState(readHash());
  const [health, setHealth] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);
  // The run shown on the Invoices page. Kept here so it survives switching tabs while it processes.
  const [current, setCurrent] = useState(run ? { id: run, live: false } : null);
  const [waiting, setWaiting] = useState(0);
  // Sidebar starts as an icon rail; the toggle (or the logo) opens it. The choice is remembered.
  const [open, setOpen] = useState(() => { try { return localStorage.getItem("sidebar") === "open"; } catch { return false; } });
  const toggle = () => setOpen((o) => { try { localStorage.setItem("sidebar", o ? "closed" : "open"); } catch {} return !o; });

  useEffect(() => {
    const on = () => setRoute(readHash());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  // Ask again every 3 s while the AI check is running, then every 2 minutes so a lapsed key shows up.
  const settled = health && (!health.ok || health.provider === "replay" || ["ok", "down"].includes(health.ai?.state));
  useEffect(() => {
    const load = () => api.health().then(setHealth).catch(() => setHealth({ ok: false }));
    if (!health) load();
    const t = setInterval(load, settled ? 120000 : 3000);
    return () => clearInterval(t);
  }, [settled]);                                    // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    api.documents().then((d) => setWaiting(d.filter((x) => x.status === "NEEDS_REVIEW" && x.source !== "history").length)).catch(() => {});
  }, [refreshKey]);

  // While you're on another tab, notice when the processing run finishes (its result becomes readable),
  // so the sidebar dot stops and coming back shows the result instead of replaying the stages.
  useEffect(() => {
    if (!current?.live || tab === "process") return;
    const t = setInterval(() => {
      api.run(current.id).then(() => {
        setCurrent((c) => (c?.id === current.id ? { ...c, live: false } : c));
        setRefreshKey((k) => k + 1);
      }).catch(() => {});                               // not finished yet
    }, 2000);
    return () => clearInterval(t);
  }, [current?.id, current?.live, tab]);

  const go = (t, r) => { window.location.hash = `#/${t}${r ? `/${r}` : ""}`; };
  const openFromDashboard = (id) => { setCurrent({ id, live: false }); go("process", id); };
  const reset = async () => {
    if (!confirm("Start over? This clears processed invoices, added vendors and raised POs, and restores the original PO balances.")) return;
    await api.reset(); setCurrent(null); setRefreshKey((k) => k + 1); go("process");
  };

  return (
    <div className="flex min-h-full">
      <aside className={`sticky top-0 hidden h-screen shrink-0 flex-col overflow-hidden border-r border-line bg-white transition-[width] duration-[400ms] ease-in-out md:flex ${open ? "w-60" : "w-[76px]"}`}>
        <button onClick={toggle} title={open ? "Close menu" : "Open menu"}
          className={`flex items-center gap-3 py-6 text-left ${open ? "px-6" : "justify-center px-0"}`}>
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand text-white">
            <svg viewBox="0 0 32 32" className="h-5 w-5"><path d="M9 9h14M9 16h14M9 23h8" stroke="currentColor" strokeWidth="2.8" strokeLinecap="round" /></svg>
          </span>
          {open && (
            <div className="whitespace-nowrap leading-tight">
              <div className="text-[17px] font-extrabold">Invoice Agent</div>
              <div className="text-xs text-muted">Accounts payable</div>
            </div>
          )}
        </button>
        <div className={`border-t border-line ${open ? "mx-6" : "mx-4"}`} />
        <div className={`pb-2 pt-5 text-xs font-semibold text-faint ${open ? "px-6" : "text-center"}`}>Menu</div>
        <nav className="flex flex-col">
          {NAV.map(([t, label, Icon]) => {
            const active = tab === t;
            return (
              <button key={t} onClick={() => go(t)} title={open ? undefined : label}
                className={`relative flex items-center gap-3.5 py-3 text-left text-[15px] font-semibold transition ${open ? "px-6" : "justify-center"} ${active ? "bg-brand-soft/60 text-brand" : "text-ink/80 hover:bg-page hover:text-ink"}`}>
                {active && <span className="absolute inset-y-0 left-0 w-1 rounded-r bg-brand" />}
                <Icon size={19} className={`shrink-0 ${active ? "text-brand" : "text-faint"}`} />
                {open && <span className="whitespace-nowrap">{label}</span>}
                {t === "process" && current?.live && !active && (
                  <span className={`h-2 w-2 animate-pulse rounded-full bg-brand ${open ? "ml-auto" : "absolute right-4 top-2"}`} title="An invoice is processing" />
                )}
                {t === "dashboard" && waiting > 0 && (open
                  ? <span className="ml-auto rounded-full bg-rose-50 px-2 py-0.5 text-xs font-bold text-rose-500" title="Invoices waiting for review">{waiting}</span>
                  : <span className="absolute right-4 top-2 h-2 w-2 rounded-full bg-rose-500" title={`${waiting} waiting for review`} />)}
              </button>
            );
          })}
        </nav>
        <div className={`mt-auto pb-6 ${open ? "px-6" : "px-4"}`}>
          <div className="border-t border-line pt-5">
            {open ? (
              <>
                <div className="flex items-center gap-2 whitespace-nowrap text-[15px] font-bold"><span className="h-2 w-2 rounded-full bg-emerald-500" /> {(health?.buyer?.name || "…").replace(/\s+(Private Limited|Pvt\.? Ltd\.?)$/i, "")}</div>
                <div className="whitespace-nowrap pl-4 text-xs text-muted">{health?.buyer ? `GSTIN ${health.buyer.gstin}` : ""}</div>
              </>
            ) : (
              <div className="flex justify-center" title={health?.buyer ? `${health.buyer.name} · GSTIN ${health.buyer.gstin}` : ""}>
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
              </div>
            )}
          </div>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex items-center gap-3 border-b border-line bg-white/95 px-4 py-3.5 backdrop-blur sm:px-6 md:gap-4 md:px-8">
          <button onClick={toggle} title={open ? "Close menu" : "Open menu"} aria-label={open ? "Close menu" : "Open menu"}
            className="-ml-2 hidden rounded-lg p-2 text-muted transition hover:bg-page hover:text-ink md:block">
            {open ? <PanelLeftClose size={19} /> : <PanelLeftOpen size={19} />}
          </button>
          <h1 className="hidden text-lg font-extrabold md:block">{TITLES[tab]}</h1>
          <nav className="-mx-1 flex min-w-0 flex-1 gap-1 overflow-x-auto px-1 md:hidden">
            {NAV.map(([t, label]) => <button key={t} onClick={() => go(t)} className={`shrink-0 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm font-semibold ${tab === t ? "bg-brand-soft text-brand" : "text-muted"}`}>{label}</button>)}
          </nav>
          <div className="ml-auto flex shrink-0 items-center gap-3">
            {health && aiBadge(health) && (() => {
              const [label, good, tip] = aiBadge(health);
              const tone = good === null ? "bg-slate-100 text-slate-500" : good ? "bg-brand-soft text-brand" : "bg-rose-50 text-rose-600";
              const dot = good === null ? "animate-pulse bg-slate-400" : good ? "bg-brand" : "bg-rose-500";
              return (
                <span title={tip} className={`hidden items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold sm:flex ${tone}`}>
                  <span className={`h-1.5 w-1.5 rounded-full ${dot}`} /> {label}
                </span>
              );
            })()}
            <button className="btn-plain" onClick={reset} aria-label="Reset demo"><RotateCcw size={15} /> <span className="hidden sm:inline">Reset demo</span></button>
          </div>
        </header>
        <main className="px-4 py-6 sm:px-6 md:px-8">
          {tab === "process" && <ProcessPage current={current} setCurrent={setCurrent} onChange={() => setRefreshKey((k) => k + 1)} />}
          {tab === "dashboard" && <Dashboard refreshKey={refreshKey} onOpenRun={openFromDashboard} onChange={() => setRefreshKey((k) => k + 1)} />}
          {tab === "pos" && <PurchaseOrders refreshKey={refreshKey} />}
          {tab === "vendors" && <Vendors refreshKey={refreshKey} />}
        </main>
      </div>
    </div>
  );
}
