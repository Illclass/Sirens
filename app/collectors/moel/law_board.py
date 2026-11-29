"""고용노동부 법령 게시판 공통 수집과 첨부 검증"""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup
from olefile import OleFileIO

from app.collectors.html import body_from_snapshot, body_text

from .archives import archived_attachment, restore_attachment
from .client import CollectionError, MoelClient, ORIGIN
from .state import locked, read_state, write_json


class AttachmentIntegrityError(ValueError):
    """누락 또는 손상된 수집 기록이나 첨부"""


def numeric_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9]+", value) is not None


def stored_post_body(root, post):
    post_id = post["post_id"]

    if not numeric_id(post_id):
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    return body_from_snapshot(
        Path(root) / "raw" / f"{post_id}.html", ".board_view_wrap .b_content",
        post.get("body"), legacy_separator="\n",
    )


def read_file(path):
    if path.resolve() != path:
        raise ValueError("입력 경로에 심볼릭 링크가 포함되어 있습니다.")

    return path.read_bytes()


def attachment_path(root, post_id, attachment, *, board=None):
    file_id = attachment["file_id"]
    local = Path(attachment["local_path"])

    if (not all(isinstance(key, str) and key.isascii() and key.isdigit() for key in (post_id, file_id))
            or local.parts[:-1] != ("attachments", post_id)
            or not local.name.startswith(f"{file_id}_")):
        raise ValueError("수집 기록의 첨부 경로 또는 ID가 올바르지 않습니다.")

    source = root / local

    if source.resolve() != source:
        raise ValueError("첨부 경로에 심볼릭 링크가 포함되어 있습니다.")

    if board is not None and not source.exists() and (digest := attachment.get("sha256")):
        restore_attachment(source, board, post_id, file_id, digest)

    return source


def attachment_format(source, filename):
    suffix = Path(filename).suffix.lower()

    if suffix != ".hwpx":
        return suffix

    try:
        with source.open("rb") as file:
            if file.read(8) != bytes.fromhex("d0cf11e0a1b11ae1"):
                return suffix

            file.seek(0)
            try:
                with OleFileIO(file) as compound, compound.openstream("FileHeader") as stream:
                    if stream.read(32).startswith(b"HWP Document File"):
                        return ".hwp"
            except OSError:
                return suffix
    except FileNotFoundError as error:
        raise AttachmentIntegrityError("첨부 원본이 없습니다.") from error

    return suffix


def verify_attachment(source, expected):
    try:
        digest = file_hash(source)
    except FileNotFoundError as error:
        raise AttachmentIntegrityError("첨부 원본이 없습니다.") from error

    if digest != expected:
        raise AttachmentIntegrityError("첨부 SHA-256이 수집 기록과 다릅니다.")

    return digest


def clean(element):
    return ' '.join(element.get_text(' ', strip=True).split()) if element else ''


def parse_list(html, *, board_url):
    soup = BeautifulSoup(html, 'html.parser')
    table = soup.select_one('.board_list')

    if table is None:
        raise CollectionError('revision_list_layout_changed')

    posts = []

    for row in table.select('tbody tr'):
        link = row.select_one('a[href*="view.do?bbs_seq="]')

        if not link:
            continue

        post_id = parse_qs(urlsplit(link['href']).query).get('bbs_seq', [''])[0]

        if not post_id.isdigit():
            raise CollectionError('invalid_post_id')

        detail_url = urljoin(board_url, link['href'])

        if urlsplit(detail_url)._replace(query="", fragment="").geturl() != urljoin(board_url, "view.do"):
            raise CollectionError('invalid_board_post_url')

        post = {'post_id': post_id, 'title': clean(link),
                'source_url': detail_url,
                'department': clean(row.select_one('[aria-label="담당부서"]')),
                'registered_at': clean(row.select_one('[aria-label="등록일"]')).replace('.', '-')}
        rule_number = row.select_one('[aria-label="행정규칙번호"]')

        if rule_number is not None:
            post['rule_number'] = clean(rule_number) or None

        posts.append(post)

    if not posts and not any(word in clean(table) for word in ('없습니다', '없음')):
        raise CollectionError('revision_list_empty_unexpectedly')

    return posts


def parse_detail(html, post):
    soup = BeautifulSoup(html, 'html.parser')
    view = soup.select_one('.board_view_wrap')

    if view is None or view.select_one('.b_content') is None:
        raise CollectionError('revision_detail_layout_changed')

    fields = {}

    for entry in view.select('.b_info dl'):
        fields[clean(entry.find('dt'))] = clean(entry.find('dd'))

    if not fields.get('제목') or not fields.get('등록일'):
        raise CollectionError('revision_detail_missing_metadata')

    attachments = []
    seen = set()

    selector = 'a[href*="/common/downloadFile.do?"]'

    for link in view.select(f'.file {selector}'):
        url = urljoin(ORIGIN, link['href'])
        query = parse_qs(urlsplit(url).query)
        file_id = query.get('file_seq', [''])[0]

        if not file_id.isdigit() or query.get('bbs_seq') != [post['post_id']]:
            raise CollectionError('invalid_attachment_identity')

        if file_id in seen:
            continue

        seen.add(file_id)
        name = clean(link)

        if name == '다운로드':
            name = link.get('title', '').removesuffix(' 다운로드')

        safe_name = re.sub(r'[\\/\x00-\x1f]', '_', name).strip(' .')[:160] or 'attachment'
        attachments.append({'file_id': file_id, 'filename': name, 'source_url': url,
                            'local_path': f"attachments/{post['post_id']}/{file_id}_{safe_name}"})

    content = view.select_one('.b_content')

    record = {**post, 'title': fields['제목'], 'law_type': fields.get('유형'),
              'department': fields.get('담당부서'), 'contact_name': fields.get('담당자'),
              'contact_phone': fields.get('전화번호'), 'registered_at': fields['등록일'],
              'body': body_text(content), 'attachments': attachments,
              'collected_at': datetime.now(timezone.utc).isoformat()}

    if soup.select_one('.board_btns .blist'):
        boxes = view.select('.file')
        rows = view.select('.file > ul.list > li')
        row_links = [row.select(selector) for row in rows]

        if (len(boxes) > 1 or (boxes and boxes[0].select_one('ul.list') is None)
                or len(rows) != len(attachments)
                or any(len({parse_qs(urlsplit(link['href']).query).get('file_seq', [''])[0]
                            for link in links}) != 1 for links in row_links)
                or sum(map(len, row_links)) != len(view.select(selector))):
            raise CollectionError('incomplete_attachment_manifest')

        record['attachment_manifest'] = [item['file_id'] for item in attachments]

    return record


def discover(client, known, *, limit=None, max_pages=1000, board_url, refresh_pages=0, baseline_ids=None):
    selected, seen, pages = [], set(), set()
    baseline = known if baseline_ids is None else baseline_ids
    boundary = min(map(int, baseline), default=None) if refresh_pages else None

    for page in range(1, max_pages + 1):
        rows = parse_list(client.html(f'{board_url}?pageIndex={page}'), board_url=board_url)

        if not rows:
            return selected

        if refresh_pages:
            signature = tuple(post['post_id'] for post in rows)

            if signature in pages and any(key not in known for key in signature):
                raise CollectionError('revision_pagination_repeated')

            pages.add(signature)

        reached_baseline = False

        for post in rows:
            key = post['post_id']

            # 고정 글 등으로 페이지 안에 과거 글이 섞여 있어도 남은 신규 글을 확인합니다.
            if boundary is not None and int(key) < boundary:
                reached_baseline = True
                continue

            if not refresh_pages and key in known:
                return selected

            if key in seen:
                if refresh_pages:
                    continue

                raise CollectionError('revision_pagination_repeated')

            seen.add(key)

            if key in known and page > refresh_pages:
                continue

            selected.append(post)

            if limit is not None and len(selected) >= limit:
                return selected

        if refresh_pages and page >= min(refresh_pages, max_pages):
            if reached_baseline or all(post['post_id'] in known for post in rows):
                return selected

    raise CollectionError('revision_page_limit_reached')


def file_hash(path):
    digest = hashlib.sha256()

    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)

    return digest.hexdigest()


def validate_collection_manifest(post, payload_hash, entry):
    if entry is None:
        return False

    if entry["status"] != "complete":
        raise ValueError("수집이 완료되지 않았습니다.")

    manifest = post.get("attachment_manifest")

    if manifest is None and "record_sha256" not in entry:
        return False

    if (entry.get("record_sha256") != payload_hash
            or manifest != [attachment["file_id"] for attachment in post["attachments"]]):
        raise AttachmentIntegrityError("확인된 첨부 목록과 수집 기록이 다릅니다.")

    return True


def complete_record(root, key, entry, *, board="revision"):
    try:
        root = root.resolve()
        path = root / 'structured' / f'{key}.json'

        if path.resolve() != path:
            return False

        raw = path.read_bytes()
        record = json.loads(raw)

        if not isinstance(record, dict) or record.get('post_id') != key:
            return False

        validate_collection_manifest(record, hashlib.sha256(raw).hexdigest(), entry)

        for item in record['attachments']:
            source = attachment_path(root, key, item)

            if source.exists() or not archived_attachment(source, board, key, item['file_id'], item['sha256']):
                verify_attachment(source, item['sha256'])

        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def unchanged_record(path, record):
    try:
        previous = json.loads(path.read_text(encoding='utf-8'))

        if 'attachment_manifest' in previous and 'attachment_manifest' not in record:
            raise CollectionError('incomplete_attachment_manifest')

        previous.pop('collected_at', None)

        for attachment in previous['attachments']:
            attachment.pop('sha256', None)
            attachment.pop('size_bytes', None)

        return previous == {key: value for key, value in record.items() if key != 'collected_at'}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def collect_board(board, board_url, parse_post, *, root, client=None, baseline_size=100,
                  max_pages=1000, progress=None, verify_completed=True, repair_ids=(), refresh_pages=0):
    if baseline_size < 1 or max_pages < 1:
        raise ValueError('collection_limits_must_be_positive')

    root, client = Path(root), client or MoelClient()
    state_path = root / 'collection' / 'state.json'

    with locked(state_path):
        state = read_state(state_path, board=board)
        initial = not state['baseline_ids']
        selected = discover(client, set(state['posts']),
                            limit=baseline_size if initial else None, max_pages=max_pages, board_url=board_url,
                            refresh_pages=0 if initial else refresh_pages, baseline_ids=state['baseline_ids'])
        refresh = set()
        discovered = 0

        for post in selected:
            key = post['post_id']

            if key in state['posts']:
                state['posts'][key]['post'] = post
                refresh.add(key)
            else:
                state['posts'][key] = {'status': 'pending', 'post': post}
                discovered += 1

        if initial:
            if not selected:
                raise CollectionError('no_baseline_posts')

            state['baseline_ids'] = [post['post_id'] for post in selected]

        # 다운로드 전에 최초 대상을 저장해 재실행 기준 유지
        write_json(state_path, state)

        summary = {'mode': 'baseline' if initial else 'incremental', 'discovered': discovered,
                   'collected': 0, 'skipped': 0, 'failed': 0}

        for key, entry in state['posts'].items():
            output = root / 'structured' / f'{key}.json'
            healthy = entry['status'] == 'complete' and (
                complete_record(root, key, entry, board=board) if verify_completed or key in repair_ids
                else output.is_file()
            )

            if healthy and key not in refresh:
                summary['skipped'] += 1
                continue

            try:
                html = client.html(entry['post']['source_url'])
                record = parse_post(html, entry['post'])

                if output.is_file() and unchanged_record(output, record) and healthy:
                    if 'attachment_manifest' in record:
                        digest = file_hash(output)

                        if entry.get('record_sha256') != digest:
                            entry['record_sha256'] = digest
                            write_json(state_path, state)

                    summary['skipped'] += 1
                    continue

                raw = root / 'raw' / f'{key}.html'
                raw.parent.mkdir(parents=True, exist_ok=True)
                raw.write_text(html, encoding='utf-8')

                for attachment in record['attachments']:
                    target = root / attachment['local_path']
                    # 실패한 게시물은 다시 다운로드하고 불완전한 파일은 제외
                    client.download(attachment['source_url'], target)
                    attachment['sha256'] = file_hash(target)
                    attachment['size_bytes'] = target.stat().st_size

                write_json(output, record)
                entry.update(status='complete')
                entry.pop('error', None)

                if 'attachment_manifest' in record:
                    entry['record_sha256'] = file_hash(output)

                summary['collected'] += 1
            except (CollectionError, OSError) as error:
                entry.update(status='failed', error=str(error) if isinstance(error, CollectionError) else 'local_io_error')
                entry.pop('record_sha256', None)
                summary['failed'] += 1

            write_json(state_path, state)

            if progress:
                progress(key, entry['status'])

        summary['baseline_size'] = len(state['baseline_ids'])
        summary['baseline_complete'] = all(state['posts'][key]['status'] == 'complete'
                                           for key in state['baseline_ids'])
        summary['total_complete'] = sum(entry['status'] == 'complete' for entry in state['posts'].values())

        return summary
