"""고용노동부 입법·행정예고 게시물과 첨부 수집"""
from urllib.parse import parse_qs, urlsplit

from app.paths import DATA_DIR
from .client import CollectionError, ORIGIN
from .law_board import collect_board, parse_detail


BOARD_URL = ORIGIN + '/info/lawinfo/lawmaking/list.do'
DEFAULT_ROOT = DATA_DIR / 'moel' / 'lawmaking'
REFRESH_PAGES = 2


def parse_notice(html, post):
    record = parse_detail(html, post)
    kind = record.pop('law_type')

    if kind not in {'입법', '행정'}:
        raise CollectionError('invalid_notice_kind')

    for attachment in record['attachments']:
        query = parse_qs(urlsplit(attachment['source_url']).query)

        if query.get('bbs_id') != ['18']:
            raise CollectionError('invalid_notice_attachment_board')

    record['notice_kind'] = kind

    return record


def collect(*, root=DEFAULT_ROOT, client=None, baseline_size=100, max_pages=1000, progress=None,
            verify_completed=True, repair_ids=()):
    return collect_board('lawmaking', BOARD_URL, parse_notice, root=root, client=client,
                         baseline_size=baseline_size, max_pages=max_pages, progress=progress,
                         verify_completed=verify_completed, repair_ids=repair_ids, refresh_pages=REFRESH_PAGES)
