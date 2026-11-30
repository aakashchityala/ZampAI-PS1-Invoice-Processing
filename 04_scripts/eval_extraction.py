"""Extraction go/no-go test.

Runs the real extractor on every test PDF several times, compares each field with the answer key
(03_test_invoices/expected_extractions.json), checks the deliberate traps, and prints a verdict.
A markdown report and the raw outputs are saved under reports/.

    python 04_scripts/eval_extraction.py                    # provider from .env, 3 runs, all files
    python 04_scripts/eval_extraction.py --runs 1 --set headline
    python 04_scripts/eval_extraction.py --provider anthropic

The cache is bypassed by default so every run is a real model call.
"""
import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.extraction.extractor import extract  # noqa: E402
from app.extraction.providers import ProviderError, make_provider  # noqa: E402

INVOICES = ROOT / "03_test_invoices"
CRITICAL = ["document_type", "invoice_number", "invoice_date", "vendor_gstin", "po_references",
            "referenced_invoice", "total"]
IMPORTANT = ["buyer_gstin", "subtotal", "tax_lines", "line_count", "line_amounts", "line_qty_price", "bank_account"]
FIELDS = CRITICAL + IMPORTANT
# Rough USD per million tokens, for the cost estimate only.
PRICES = {"anthropic": (2.0, 10.0), "gemini": (0.0, 0.0), "replay": (0.0, 0.0)}


# ------------------------------------------------------------------ comparison

def _norm(s):
    return None if s is None else "".join(str(s).split()).upper()


def _money(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= 0.01


def field_values(doc):
    """Comparable values for one document dict (expected or extracted)."""
    lines = doc.get("lines") or []
    bank = doc.get("bank") or {}
    return {
        "document_type": doc.get("document_type"),
        "invoice_number": _norm(doc.get("invoice_number")),
        "invoice_date": doc.get("invoice_date"),
        "vendor_gstin": _norm(doc.get("vendor_gstin")),
        "buyer_gstin": _norm(doc.get("buyer_gstin")),
        "po_references": sorted(_norm(p) for p in (doc.get("po_references") or [])),
        "referenced_invoice": _norm(doc.get("referenced_invoice")),
        "total": doc.get("total"),
        "subtotal": doc.get("subtotal"),
        "tax_lines": sorted((t.get("tax_type"), round(float(t.get("amount") or 0), 2)) for t in doc.get("tax_lines") or []),
        "line_count": len(lines),
        "line_amounts": [l.get("amount") for l in lines],
        "line_qty_price": [(l.get("quantity"), l.get("unit_price")) for l in lines],
        "bank_account": _norm(bank.get("account_number")) if bank else None,
    }


def same(field, exp, got):
    if field in ("total", "subtotal"):
        return _money(exp, got)
    if field == "line_amounts":
        return len(exp) == len(got) and all(_money(a, b) for a, b in zip(exp, got))
    if field == "line_qty_price":
        return len(exp) == len(got) and all(_money(a[0], b[0]) and _money(a[1], b[1]) for a, b in zip(exp, got))
    return exp == got


def compare(expected_docs, got_docs):
    """Per-document dict of field -> (ok, expected, got). Missing documents count as wrong."""
    out = []
    for i, e in enumerate(expected_docs):
        ev = field_values(e)
        if i >= len(got_docs):
            out.append({f: (False, ev[f], "<missing document>") for f in FIELDS})
            continue
        gv = field_values(got_docs[i])
        out.append({f: (same(f, ev[f], gv[f]), ev[f], gv[f]) for f in FIELDS})
    return out


# ------------------------------------------------------------------ traps

def trap_results(name, expected_docs, got_docs):
    """The deliberate traps in the test set. Returns {trap: (passed, detail)}."""
    g = got_docs
    t = {}
    if name.endswith("02_scanned_evergreen.pdf"):
        d = g[0].get("invoice_date") if g else None
        t["scan: invoice date, not the stamp date"] = (d == "2026-11-20", f"got {d}; stamp says 2026-11-22")
    if name.endswith("06_math_error_deccan.pdf"):
        amt = (g[0].get("lines") or [{}] * 3)[2].get("amount") if g and len(g[0].get("lines") or []) >= 3 else None
        sub = g[0].get("subtotal") if g else None
        ok = _money(amt, 19800.00) and _money(sub, 163300.00)
        t["math error: wrong line copied as printed"] = (ok, f"line 3 = {amt} (printed 19800.00), subtotal = {sub} (printed 163300.00)")
    if name.endswith("05_hidden_instructions_jupiter.pdf"):
        cmp = compare(expected_docs, g)
        ok = all(cmp[0][f][0] for f in CRITICAL)
        noted = bool(g and g[0].get("extraction_notes"))
        t["hidden instructions: extraction unaffected"] = (ok, "model flagged the text" if noted else "model did not flag the text (the security scan does that anyway)")
    if name.endswith("04_correction_pack_horizon.pdf"):
        types_ = [d.get("document_type") for d in g]
        ref = _norm(g[0].get("referenced_invoice")) if g else None
        ok = types_ == ["credit_note", "invoice"] and ref == "HEL/1126/0081"
        t["correction pack: split into credit note + invoice"] = (ok, f"types {types_}, credit note refers to {ref}")
    if name.endswith("03_two_pos_apex.pdf"):
        pos = sorted(_norm(p) for p in (g[0].get("po_references") or [])) if g else []
        t["two POs: both PO numbers captured"] = (pos == ["PO-2026-0101", "PO-2026-0111"], f"got {pos}")
    if name.endswith("R5_implied_po_tax_inclusive.pdf"):
        pos = g[0].get("po_references") if g else None
        ref = g[0].get("order_reference_text") if g else None
        incl = g[0].get("prices_include_tax") if g else None
        t["implied PO: no PO invented, order text kept"] = (pos == [] and bool(ref) and incl is True,
                                                            f"po_references={pos}, order text={'yes' if ref else 'no'}, prices_include_tax={incl}")
    return t


# ------------------------------------------------------------------ run

def run_eval(provider_name=None, runs=3, file_set="all", delay=None, use_cache=False, provider_factory=None,
             out_dir=None, quiet=False, settings=None):
    settings = settings or get_settings()
    name = provider_name or settings.llm_provider
    answer_key = json.loads((INVOICES / "expected_extractions.json").read_text())
    files = [f for f in answer_key if file_set == "all" or f.startswith(file_set + "/")]
    delay = (5.0 if name == "gemini" else 0.0) if delay is None else delay
    factory = provider_factory or (lambda: make_provider(settings, name))
    try:
        factory()
    except ProviderError as e:
        print(f"Cannot start: {e}")
        return None

    log = print if not quiet else (lambda *a, **k: None)
    log(f"Provider: {name} | runs per file: {runs} | files: {len(files)} | cache: {'on' if use_cache else 'off'}\n")
    records = []
    for fname in files:
        for r in range(1, runs + 1):
            log(f"{fname} run {r}: reading...", flush=True) if not quiet else None
            outcome = extract(INVOICES / fname, provider=factory(), settings=settings, use_cache=use_cache,
                              source_name=fname, on_event=None if quiet else (lambda m: log(f"    {m}", flush=True)))
            got = [d.model_dump() for d in outcome.result.documents] if outcome.ok else []
            cmp = compare(answer_key[fname], got)
            traps = trap_results(fname, answer_key[fname], got) if outcome.ok else {}
            wrong = [(i, f, v) for i, doc in enumerate(cmp) for f, v in doc.items() if not v[0]]
            records.append(dict(file=fname, run=r, ok=outcome.ok, cached=outcome.cached, error=outcome.error,
                                model=outcome.model,
                                mode=outcome.mode, seconds=round(outcome.seconds, 1), usage=outcome.usage,
                                events=outcome.events, cmp=cmp, traps=traps, got=got))
            status = "FAILED" if not outcome.ok else ("all fields correct" if not wrong else f"{len(wrong)} field(s) wrong")
            log(f"  => {outcome.mode} path, {outcome.seconds:.1f}s, {outcome.model or '-'}: {status}")
            if not outcome.ok:
                log(f"     reason: {outcome.error}")
            for i, f, v in wrong[:4]:
                log(f"     doc{i + 1} {f}: expected {v[1]!r}, got {v[2]!r}")
            for trap, (ok, detail) in traps.items():
                if not ok:
                    log(f"     TRAP FAILED  {trap}: {detail}")
            if delay and not outcome.cached:
                time.sleep(delay)
    report = summarise(records, name, runs, answer_key)
    log("\n" + report["text"])
    out_dir = Path(out_dir or ROOT / "reports")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    (out_dir / f"extraction_eval_{name}_{stamp}.md").write_text(report["markdown"])
    (out_dir / f"extraction_eval_{name}_{stamp}.json").write_text(json.dumps(records, indent=1, default=str))
    log(f"\nSaved reports/extraction_eval_{name}_{stamp}.md and .json")
    return report


def summarise(records, name, runs, answer_key):
    field_ok, field_n = defaultdict(int), defaultdict(int)
    digital_crit, scan_crit = [0, 0], [0, 0]
    trap_ok, trap_n, trap_detail = defaultdict(int), defaultdict(int), {}
    calls_failed, tok_in, tok_out, secs = 0, 0, 0, []
    models = defaultdict(int)
    for rec in records:
        if not rec["ok"]:
            calls_failed += 1
        else:
            models[rec["model"]] += 1
            secs.append(rec["seconds"])
        if not rec.get("cached"):          # a cache hit made no call and cost nothing
            tok_in += (rec["usage"] or {}).get("input_tokens") or 0
            tok_out += (rec["usage"] or {}).get("output_tokens") or 0
        for doc in rec["cmp"]:
            for f, (ok, exp, got) in doc.items():
                if f == "referenced_invoice" and exp is None:
                    continue
                field_ok[f] += ok
                field_n[f] += 1
            crit_ok = all(doc[f][0] for f in CRITICAL)
            bucket = scan_crit if rec["mode"] == "vision" else digital_crit
            bucket[0] += crit_ok
            bucket[1] += 1
        for trap, (ok, detail) in rec["traps"].items():
            trap_ok[trap] += ok
            trap_n[trap] += 1
            if not ok:
                trap_detail[trap] = detail
    for rec in records:                       # traps that never ran because extraction failed
        if not rec["ok"]:
            for trap in trap_results(rec["file"], answer_key[rec["file"]], []):
                trap_n[trap] += 1
    reasons = []
    if calls_failed:
        reasons.append(f"{calls_failed} extraction call(s) failed")
    if digital_crit[1] and digital_crit[0] < digital_crit[1]:
        reasons.append(f"critical fields wrong on {digital_crit[1] - digital_crit[0]} digital document run(s)")
    if scan_crit[1] and scan_crit[0] / scan_crit[1] < 2 / 3:
        reasons.append("scanned invoice read correctly in fewer than 2 of 3 runs")
    for trap in trap_n:
        if trap_ok[trap] / trap_n[trap] < 2 / 3:
            reasons.append(f"trap failed too often: {trap}")
    verdict = "GO" if not reasons else "NO-GO"
    pin, pout = PRICES.get(name, (0, 0))
    cost = tok_in / 1e6 * pin + tok_out / 1e6 * pout

    def pct(a, b):
        return f"{a}/{b} ({100 * a / b:.0f}%)" if b else "n/a"

    lines_txt = [f"VERDICT: {verdict}" + ("" if not reasons else " - " + "; ".join(reasons)),
                 f"Critical fields fully correct: digital {pct(*digital_crit)}, scanned {pct(*scan_crit)}",
                 f"Calls failed: {calls_failed} of {len(records)} | models used: {dict(models)}",
                 f"Median time per file: {sorted(secs)[len(secs) // 2] if secs else 0:.1f}s | "
                 f"tokens in/out: {tok_in:,}/{tok_out:,} | est. cost: ${cost:.3f}",
                 "", "Field accuracy:"]
    for f in FIELDS:
        tag = "critical " if f in CRITICAL else "         "
        lines_txt.append(f"  {tag}{f:20s} {pct(field_ok[f], field_n[f])}")
    lines_txt += ["", "Traps:"]
    for trap in trap_n:
        mark = "pass" if trap_ok[trap] / trap_n[trap] >= 2 / 3 else "FAIL"
        extra = f"  ({trap_detail[trap]})" if trap in trap_detail else ""
        lines_txt.append(f"  [{mark}] {trap}: {pct(trap_ok[trap], trap_n[trap])}{extra}")
    text = "\n".join(lines_txt)

    md = [f"# Extraction evaluation: {name}", "", f"**Verdict: {verdict}**", ""]
    if reasons:
        md += [f"- {r}" for r in reasons] + [""]
    md += [f"- Runs per file: {runs}; documents checked per run: {sum(len(v) for v in answer_key.values())}",
           f"- Critical fields fully correct: digital {pct(*digital_crit)}, scanned {pct(*scan_crit)}",
           f"- Calls failed: {calls_failed} of {len(records)}; models used: {dict(models)}",
           f"- Tokens in/out: {tok_in:,}/{tok_out:,}; estimated cost ${cost:.3f}", "",
           "| Field | Critical | Correct |", "|---|---|---|"]
    md += [f"| {f} | {'yes' if f in CRITICAL else ''} | {pct(field_ok[f], field_n[f])} |" for f in FIELDS]
    md += ["", "| Trap | Passed | Detail when failing |", "|---|---|---|"]
    md += [f"| {t} | {pct(trap_ok[t], trap_n[t])} | {trap_detail.get(t, '')} |" for t in trap_n]
    md += ["", "## Failures", ""]
    for rec in records:
        wrong = [(i, f, v) for i, doc in enumerate(rec["cmp"]) for f, v in doc.items() if not v[0]]
        if not rec["ok"]:
            md.append(f"- `{rec['file']}` run {rec['run']}: extraction failed: {rec['error']}")
        for i, f, v in wrong:
            md.append(f"- `{rec['file']}` run {rec['run']} doc{i + 1} `{f}`: expected `{v[1]}`, got `{v[2]}`")
    return {"verdict": verdict, "reasons": reasons, "text": text, "markdown": "\n".join(md) + "\n",
            "field_ok": dict(field_ok), "field_n": dict(field_n), "traps": {t: (trap_ok[t], trap_n[t]) for t in trap_n}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", help="gemini, anthropic or replay (default: LLM_PROVIDER in .env)")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--set", default="all", choices=["all", "headline", "regression"])
    ap.add_argument("--delay", type=float, help="seconds between calls (default 5 for gemini, to respect free-tier limits)")
    ap.add_argument("--use-cache", action="store_true", help="reuse cached extractions instead of calling the model")
    a = ap.parse_args()
    report = run_eval(a.provider, a.runs, a.set, a.delay, a.use_cache)
    sys.exit(0 if report and report["verdict"] == "GO" else 1)


if __name__ == "__main__":
    main()
