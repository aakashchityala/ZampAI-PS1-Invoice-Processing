import warnings

# Same harmless PyMuPDF warning, silenced for the scripts (eval_extraction.py, the API server).
warnings.filterwarnings("ignore", message=r"builtin type .* has no __module__ attribute", category=DeprecationWarning)
