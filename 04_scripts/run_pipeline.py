"""Process invoices end to end and print each stage as it runs.

    python 04_scripts/run_pipeline.py 03_test_invoices/headline/01_happy_path_greenleaf.pdf
    python 04_scripts/run_pipeline.py --all              # all 15 documents, in order, on a fresh database
    python 04_scripts/run_pipeline.py --all --replay     # same, offline and free (answer key instead of the AI)
    python 04_scripts/run_pipeline.py --reset            # restore the demo database
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.db import Store  # noqa: E402
from app.extraction.providers import make_provider  # noqa: E402
from app.pipeline import process_file  # noqa: E402

INV = ROOT / "03_test_invoices"
ICON = {"pass": "✓", "warn": "!", "fail": "✗", "skip": "-"}


def show(e):
    t = e["type"]
    if t == "run_started":
        print(f"\n━━ {e['file_name']}  ({e['mode']})")
    elif t == "stage":
        doc = f"doc{e['doc_index']} " if e["doc_index"] else "     "
        print(f"  {ICON.get(e['status'], '?')} {doc}{e['stage']:15s} {e['summary'][:150]}  [{e['ms']} ms]")
    elif t == "replayed":
        print(f"  ↺ {e['message']}")
    elif t == "run_finished":
        for d in e["documents"]:
            print(f"  ▶ doc{d['doc_index']} {d['decision']}  {', '.join(d['codes'])}")
            print(f"    {d['explanation']}  [{'AI-written, checked' if d['explanation_source'] == 'ai' else 'template'}]")
            print(f"    Next: {d['next_action']}")
            if d.get("vendor_email"):
                print(f"    Draft email to {d['vendor_email_to']}: {d['vendor_email']['subject']}")
                for line in d["vendor_email"]["body"].splitlines():
                    print(f"      | {line}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--replay", action="store_true", help="use the answer key instead of calling the AI")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--no-ai-text", action="store_true", help="template explanations only (no second AI call)")
    a = ap.parse_args()

    store = Store()
    if a.reset or a.all:
        store.reset()
        print("Demo database reset.")
    settings = get_settings()
    if a.no_ai_text:
        settings.ai_explanations = False
    provider = make_provider(settings, "replay") if a.replay else None
    files = list(a.files)
    if a.all:
        rows = list(csv.DictReader(open(INV / "expected_outcomes.csv")))
        files = [str(INV / f) for f in dict.fromkeys(r["file"] for r in rows)]
    for f in files:
        p = Path(f)
        src = p.resolve().relative_to(INV).as_posix() if INV in p.resolve().parents else None
        process_file(p, store=store, provider=provider, settings=settings, use_cache=not a.no_cache,
                     source_name=src, on_event=show)


if __name__ == "__main__":
    main()
