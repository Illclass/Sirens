"""고용노동부 훈령·예규·고시 게시물과 첨부 수집"""
from urllib.parse import parse_qs, urlsplit

from app.paths import DATA_DIR
from .client import CollectionError, ORIGIN
from .law_board import collect_board, parse_detail


BOARD_URL = ORIGIN + '/info/lawinfo/instruction/list.do'
DEFAULT_ROOT = DATA_DIR / 'moel' / 'instruction'
REFRESH_PAGES = 2
CHUNKED_FORMATS = frozenset({".pdf", ".hwpx", ".hwp", ".xlsx"})


def parse_instruction(html, post):
    record = parse_detail(html, post)

    for attachment in record['attachments']:
        query = parse_qs(urlsplit(attachment['source_url']).query)

        if query.get('bbs_id') != ['19']:
            raise CollectionError('invalid_instruction_attachment_board')

    return record


def collect(*, root=DEFAULT_ROOT, client=None, baseline_size=100, max_pages=1000, progress=None,
            verify_completed=True, repair_ids=()):
    return collect_board('instruction', BOARD_URL, parse_instruction, root=root, client=client,
                         baseline_size=baseline_size, max_pages=max_pages, progress=progress,
                         verify_completed=verify_completed, repair_ids=repair_ids, refresh_pages=REFRESH_PAGES)
