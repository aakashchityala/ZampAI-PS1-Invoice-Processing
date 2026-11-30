"""Loaded by pytest before anything else, so this filter also covers the warning PyMuPDF can print
when Python shuts down (the 'sys:1: DeprecationWarning' line), which pytest.ini cannot reach."""
import warnings

warnings.filterwarnings("ignore", message=r"builtin type .* has no __module__ attribute", category=DeprecationWarning)
