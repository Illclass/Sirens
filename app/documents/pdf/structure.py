"""Assemble PDF elements using an explicitly selected document layout."""
from collections.abc import Callable
from dataclasses import dataclass

from .extract import extract_page, open_pdf
from .layout import analyze_page
from .normalize import normalize_page


@dataclass(frozen=True)
class PdfLayout:
    detect_tables: Callable
    order_elements: Callable
    join_paragraphs: Callable
    heading_ratio: float
    table_overlap: float

    def analyze(self, page):
        return analyze_page(page, heading_ratio=self.heading_ratio, table_overlap=self.table_overlap)

    def normalize(self, page):
        return normalize_page(
            page, order_elements=self.order_elements, join_paragraphs=self.join_paragraphs,
            table_overlap=self.table_overlap,
        )


def structure_pdf(path, *, layout: PdfLayout):
    pages = []
    with open_pdf(path) as pdf:
        for page in pdf:
            data = extract_page(page)
            try:
                data.update(tables=layout.detect_tables(page), table_error=None)
            except Exception as error:
                data.update(tables=[], table_error=str(error))
            pages.append(layout.normalize(layout.analyze(data)))
    return {"source_file": str(path), "page_count": len(pages), "pages": pages}
