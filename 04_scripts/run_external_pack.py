"""Run the Kestrel Foods QC pack (05_external_pack) end to end and score it against the answer key.

    python 04_scripts/run_external_pack.py              # real extraction with the provider in .env (Claude)
    python 04_scripts/run_external_pack.py --fresh      # ignore the extraction cache: every PDF is read again
    python 04_scripts/run_external_pack.py --replay     # offline and free: stored transcriptions, rules only
    python 04_scripts/run_external_pack.py --only 07 14 # just some invoices (history-dependent ones may differ)

Uses its own database (.data/kestrel_eval.db, reset on every run), Kestrel's data and rules, and the
pack's processing date, so it never touches the Northwind demo. Prints a scorecard, checks the key
fields Claude extracted, and saves a report to reports/.
"""
import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "05_external_pack"

# Must be set before the app is imported: the data folder and rules file are read at import time.
os.environ["DATA_DIR"] = str(PACK / "data")
os.environ["RULES_FILE"] = str(PACK / "rules.yaml")
os.environ["PROCESSING_DATE"] = "2026-11-30"
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.db import Store  # noqa: E402
from app.extraction.providers import ReplayProvider  # noqa: E402
from app.pipeline import process_file  # noqa: E402

KNOWN_GAPS = {"invoices/INV_20_Sahyadri.pdf": "3-way match: no goods-receipt (GRN) data in the app"}
FIELDS = ("invoice_number", "invoice_date", "vendor_gstin", "buyer_gstin", "po_references", "subtotal", "total")


def _taxes(d):
    return sorted((t["tax_type"], t.get("rate_percent"), t["amount"]) for t in d.get("tax_lines") or [])


def field_diffs(got, ref):
    """Fields where what the model read differs from the reference transcription."""
    out = []
    for f in FIELDS:
        g, r = got.get(f), ref.get(f)
        if isinstance(r, float) or isinstance(g, float):
            same = (g is None and r is None) or (g is not None and r is not None and abs(float(g) - float(r)) < 0.01)
        else:
            same = g == r
        if not same:
            out.append(f"{f}: read {g!r}, printed {r!r}")
    if _taxes(got) != _taxes(ref):
        out.append(f"tax_lines: read {_taxes(got)}, printed {_taxes(ref)}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--replay", action="store_true", help="use the stored transcriptions instead of calling the AI")
    ap.add_argument("--fresh", action="store_true", help="bypass the extraction cache")
    ap.add_argument("--ai-text", action="store_true", help="also write AI explanations (a second model call each)")
    ap.add_argument("--only", nargs="*", help="invoice numbers to run, e.g. 07 14")
    a = ap.parse_args()

    expected = list(csv.DictReader(open(PACK / "expected_outcomes.csv")))
    if a.only:
        expected = [e for e in expected if any(f"INV_{n.zfill(2)}_" in e["file"] for n in a.only)]
    reference = json.loads((PACK / "extractions.json").read_text())

    settings = get_settings()
    settings.ai_explanations = a.ai_text
    store = Store(ROOT / ".data" / "kestrel_eval.db")
    store.reset()
    if store.buyer()["gstin"] != "29AAKCK4821M1Z0":
        sys.exit("Kestrel data did not load; check 05_external_pack/data")

    mode = "replay (stored transcriptions)" if a.replay else f"{settings.llm_provider}"
    print(f"Kestrel QC pack: {len(expected)} invoices, extraction: {mode}, processing date 2026-11-30\n")
    rows, t0 = [], time.monotonic()
    for e in expected:
        f = e["file"]
        provider = ReplayProvider(PACK / "extractions.json") if a.replay else None
        if provider:
            provider.source_name = f
        t = time.monotonic()
        run = process_file(PACK / f, store=store, provider=provider, settings=settings,
                           use_cache=not a.fresh, source_name=f if a.replay else None)
        d = run["documents"][0]
        ex = next((s for s in run["file_stages"] if s["stage"] == "extraction"), {})
        docs = (ex.get("data") or {}).get("documents") or []
        diffs = field_diffs(docs[0], reference[f][0]) if docs and not a.replay else []
        ok = d["decision"] == e["expected_decision"]
        verdict = "PASS" if ok else ("GAP " if f in KNOWN_GAPS else "FAIL")
        rows.append({"no": e["test_no"], "file": f, "scenario": e["scenario"], "expected": e["expected_decision"],
                     "key": e["answer_key_decision"], "got": d["decision"], "codes": d["codes"], "verdict": verdict,
                     "diffs": diffs, "cached": (ex.get("data") or {}).get("cached"),
                     "seconds": round(time.monotonic() - t, 1)})
        flag = "  ⚠ read differently: " + "; ".join(diffs) if diffs else ""
        print(f"{verdict}  {Path(f).name:28s} expected {e['expected_decision']:13s} got {d['decision']:13s} "
              f"{', '.join(d['codes'])}{flag}")

    passed = sum(r["verdict"] == "PASS" for r in rows)
    gaps = [r for r in rows if r["verdict"] == "GAP "]
    fails = [r for r in rows if r["verdict"] == "FAIL"]
    read_diff = [r for r in rows if r["diffs"]]
    print(f"\nScore: {passed}/{len(rows)} match the answer key"
          + (f"; {len(gaps)} known gap(s)" if gaps else "") + (f"; {len(fails)} UNEXPECTED" if fails else ""))
    for r in gaps:
        print(f"  known gap  {Path(r['file']).name}: {KNOWN_GAPS[r['file']]}")
    if not a.replay:
        print(f"Extraction: {len(rows) - len(read_diff)}/{len(rows)} invoices read exactly as printed on key fields")
    print(f"Took {time.monotonic() - t0:.0f}s")

    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    out = ROOT / "reports" / f"external_pack_{'replay' if a.replay else settings.llm_provider}_{stamp}.md"
    out.parent.mkdir(exist_ok=True)
    lines = [f"# Kestrel QC pack: {passed}/{len(rows)}", "",
             f"Extraction: {mode}. Processing date 2026-11-30. Data and rules: `05_external_pack/`.", "",
             "| # | Invoice | Scenario | Answer key | Got | Reason codes | Result |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['no']} | {Path(r['file']).name} | {r['scenario']} | {r['key']} | {r['got']} | "
                     f"{', '.join(r['codes'])} | {r['verdict'].strip()} |")
    if read_diff:
        lines += ["", "## Fields read differently from the printed values", ""]
        lines += [f"- {Path(r['file']).name}: " + "; ".join(r["diffs"]) for r in read_diff]
    out.write_text("\n".join(lines) + "\n")
    print(f"Report: {out.relative_to(ROOT)}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
