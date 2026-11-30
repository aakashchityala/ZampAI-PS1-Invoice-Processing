"""Loaded by pytest before anything else, so this filter also covers the warning PyMuPDF can print
when Python shuts down (the 'sys:1: DeprecationWarning' line), which pytest.ini cannot reach."""
import os
import warnings

# Date checks compare against "today"; pin it so the suite gives the same result on any day.
os.environ.setdefault("PROCESSING_DATE", "2026-11-30")

warnings.filterwarnings("ignore", message=r"builtin type .* has no __module__ attribute", category=DeprecationWarning)
