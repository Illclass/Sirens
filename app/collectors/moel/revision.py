"""최근 제·개정 법령 최초 100건과 이후 신규 게시물 수집"""
from app.paths import DATA_DIR
from .client import ORIGIN
from .law_board import (
    AttachmentIntegrityError, attachment_format, attachment_path, collect_board,
    discover as discover_board, file_hash, parse_detail, parse_list as parse_board_list,
    verify_attachment,
)

BOARD_URL = ORIGIN + '/info/lawinfo/revision/list.do'
DEFAULT_ROOT = DATA_DIR / 'moel' / 'revision'
REFRESH_PAGES = 2


def parse_list(html, *, board_url=BOARD_URL):
    return parse_board_list(html, board_url=board_url)


def discover(client, known, *, limit=None, max_pages=1000, board_url=BOARD_URL):
    return discover_board(client, known, limit=limit, max_pages=max_pages, board_url=board_url)


def collect(*, root=DEFAULT_ROOT, client=None, baseline_size=100, max_pages=1000, progress=None,
            verify_completed=True, repair_ids=()):
    return collect_board('revision', BOARD_URL, parse_detail, root=root, client=client,
                         baseline_size=baseline_size, max_pages=max_pages, progress=progress,
                         verify_completed=verify_completed, repair_ids=repair_ids, refresh_pages=REFRESH_PAGES)
