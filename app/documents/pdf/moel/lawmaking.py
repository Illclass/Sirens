"""입법·행정예고 PDF의 예고문·첨부 본문 읽기 규칙."""
from functools import partial

from ..normalize import merge_paragraphs, top_left_order
from ..structure import PdfLayout, structure_pdf
from ..tables import join_table_lines, read_table_cells


def detect_lawmaking_tables(page):
    return read_table_cells(page, page.find_tables(add_lines=join_table_lines(page), snap_x_tolerance=1.5))


PUBLIC_NOTICE = PdfLayout(
    detect_tables=detect_lawmaking_tables,
    order_elements=top_left_order,
    join_paragraphs=partial(merge_paragraphs, gap_ratio=1.05, indent_ratio=1.7,
                            start_markers=("○", "□", "※", "•", "▪", "v (", "- ")),
    heading_ratio=1.3,
    table_overlap=0.6,
)
structure_lawmaking_pdf = partial(structure_pdf, layout=PUBLIC_NOTICE)
