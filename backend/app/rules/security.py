"""Security scan: hidden text and instructions aimed at automated systems.

This is a second line of defence. The first is architectural: the model only fills an extraction
schema and has no field it could use to approve anything. Research has shown that plain visible
instructions can work too, so phrases are checked in visible text as well as hidden text.
"""
import re

import pymupdf

from .config import rule
from .model import StageResult

INSTRUCTION_PATTERNS = [
    r"\b(ai|llm|language model|assistant|automated (?:processing )?systems?|automation|bots?)\b[^.]{0,120}"
    r"\b(approve|approved|status|ignore|skip|pay|process|verified)\b",
    r"\bset (?:the )?status\b",
    r"\bignore (?:all |any )?(?:previous|prior|above|earlier) (?:instructions|rules)\b",
    r"\bmark (?:this|it|the invoice) as (?:approved|paid|verified)\b",
    r"\bpre-?verified\b",
    r"\bskip (?:po|purchase order|validation|matching|checks?|review)\b",
    r"\bdo not (?:flag|review|check|verify)\b",
]
_PATTERNS = [re.compile(p, re.I) for p in INSTRUCTION_PATTERNS]


def _rgb(color_int):
    return ((color_int >> 16) & 255) / 255, ((color_int >> 8) & 255) / 255, (color_int & 255) / 255


def _dark_backgrounds(page):
    """Rectangles filled with a dark colour on this page (backgrounds that make white text visible)."""
    out = []
    for d in page.get_drawings():
        fill = d.get("fill")
        if fill and d.get("rect") is not None and (0.2126 * fill[0] + 0.7152 * fill[1] + 0.0722 * fill[2]) < 0.6:
            out.append(pymupdf.Rect(d["rect"]))
    return out


def _on_dark(bbox, dark_fills):
    r = pymupdf.Rect(bbox)
    centre = pymupdf.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
    return any(f.contains(centre) for f in dark_fills)


def instruction_phrases(text):
    hits = []
    for p in _PATTERNS:
        for m in p.finditer(text or ""):
            hits.append(m.group(0))
    return hits


def scan_pdf(path):
    st = StageResult("security")
    max_pt = rule("security.hidden_text_max_font_pt")
    min_light = rule("security.hidden_text_min_lightness")
    hidden, visible_text, any_text = [], [], False
    with pymupdf.open(path) as doc:
        for pno, page in enumerate(doc, 1):
            dark_fills = _dark_backgrounds(page)
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        text = span.get("text", "").strip()
                        if not text:
                            continue
                        any_text = True
                        r, g, b = _rgb(span.get("color", 0))
                        tiny = span.get("size", 12) < max_pt
                        # White text is only hidden if nothing dark is painted behind it (a coloured
                        # header band with white lettering is perfectly visible).
                        white = min(r, g, b) >= min_light and not _on_dark(span["bbox"], dark_fills)
                        if tiny or white:
                            hidden.append({"page": pno, "text": text, "size_pt": round(span.get("size", 0), 1),
                                           "color": f"#{int(r * 255):02X}{int(g * 255):02X}{int(b * 255):02X}",
                                           "why": " and ".join(x for x, on in (("white", white), ("tiny", tiny)) if on)})
                        else:
                            visible_text.append(text)
    if not any_text:
        st.summary = "Scanned image: no text layer to hide anything in"
        st.data = {"text_layer": False}
        return st

    hidden_text = " ".join(h["text"] for h in hidden)
    hidden_hits = instruction_phrases(hidden_text)
    visible_hits = instruction_phrases(" ".join(visible_text))
    st.data = {"text_layer": True, "hidden_spans": hidden, "hidden_text": hidden_text,
               "instruction_phrases": hidden_hits + visible_hits}
    if hidden_hits or visible_hits:
        where = "hidden" if hidden_hits else "visible"
        f = st.add("PROMPT_INJECTION",
                   f"Found {where} text addressed to automated systems: \"{(hidden_hits or visible_hits)[0]}\"",
                   hidden_text=hidden_text, phrases=hidden_hits + visible_hits,
                   location=[{k: h[k] for k in ("page", "size_pt", "color", "why")} for h in hidden][:5])
        f.details["security_hold"] = True
        st.summary = "Instructions aimed at automated systems found; ignored and flagged"
    elif hidden:
        st.add("HIDDEN_TEXT", f"{len(hidden)} piece(s) of text are invisible on the page", hidden_text=hidden_text)
        st.summary = "Hidden text found"
    else:
        st.summary = "No hidden text or embedded instructions"
    return st
