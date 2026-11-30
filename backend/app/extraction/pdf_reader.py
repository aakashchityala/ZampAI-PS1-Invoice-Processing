"""Read a PDF once: hash it, pull each page's text layer, and render page images on demand.

A page with almost no text is treated as a scan, and the whole file goes to the model as images.
Otherwise the model gets the text layer, which is cheaper and lets later stages check that every
extracted value really appears in the document.
"""
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

MIN_TEXT_CHARS = 40
LONG_EDGE_PX = 1568   # Claude's recommended maximum; also plenty for Gemini
JPEG_QUALITY = 85


@dataclass
class Page:
    number: int
    text: str

    @property
    def has_text_layer(self):
        return len(self.text.strip()) >= MIN_TEXT_CHARS


@dataclass
class PdfContent:
    path: Path
    sha256: str
    pages: list = field(default_factory=list)

    @property
    def is_scanned(self):
        return any(not p.has_text_layer for p in self.pages)

    @property
    def mode(self):
        return "vision" if self.is_scanned else "text"

    def text_with_page_markers(self):
        return "\n\n".join(f"=== PAGE {p.number} ===\n{p.text.strip()}" for p in self.pages)

    def page_images(self):
        """Each page as (jpeg_bytes, "image/jpeg"), sized so the long edge is about LONG_EDGE_PX."""
        out = []
        with pymupdf.open(self.path) as doc:
            for page in doc:
                long_edge_pt = max(page.rect.width, page.rect.height)
                zoom = LONG_EDGE_PX / long_edge_pt
                pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
                out.append((pix.tobytes("jpeg", jpg_quality=JPEG_QUALITY), "image/jpeg"))
        return out


def read_pdf(path):
    path = Path(path)
    data = path.read_bytes()
    content = PdfContent(path=path, sha256=hashlib.sha256(data).hexdigest())
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for i, page in enumerate(doc, 1):
            content.pages.append(Page(number=i, text=page.get_text("text", sort=True)))
    return content
