"""Idempotent KOSHA image collection, independent of the downstream pipeline."""
import hashlib
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.paths import DATA_DIR
from app.collectors.kosha.client import CollectionError, KoshaClient, image_url
from app.collectors.kosha.existing import ExistingIndex, normalized_name, read_db_snapshot
from app.collectors.kosha.state import locked_state, read_state, save_state

IMAGE_DIR = DATA_DIR / 'sirens/downloaded_cards'
STATE_PATH = DATA_DIR / 'sirens/collection/state.json'
EXISTING_JSON = DATA_DIR / 'sirens/all_accidents.json'
NAME = re.compile(r'^\((\d{6})\)중대재해\s*발생\s*알림\((\d+)\)(?:[^/\\]*)_(건설|제조|기타)(\d{3,})\.(png|jpe?g)$', re.IGNORECASE)


@dataclass
class CollectionResult:
    status: str = 'no_new_data'
    downloaded: list = field(default_factory=list)
    failed: list = field(default_factory=list)
    held: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    existing_count: int = 0
    discovered_posts: int = 0
    requests_made: int = 0
    db_status: str = 'unavailable'
    has_more: bool = False

    def to_dict(self):
        return asdict(self)


def resolve_filename(source_filename: str, board_title: str) -> str:
    """Use only the authoritative attachment name; never infer any counter."""
    if not source_filename or Path(source_filename).name != source_filename or '\\' in source_filename:
        raise CollectionError('unsafe_filename')
    match = NAME.fullmatch(source_filename)
    title_date = re.match(r'^\((\d{6})\)', board_title)
    title_order = re.search(r'발생\s*알림\((\d+)\)', board_title)
    if not match or not title_date or not title_order:
        raise CollectionError('unverified_filename_rule')
    try:
        date.fromisoformat(f'20{match[1][:2]}-{match[1][2:4]}-{match[1][4:]}')
    except ValueError:
        raise CollectionError('invalid_filename_date') from None
    if match[1] != title_date[1]:
        raise CollectionError('filename_post_mismatch')
    if int(match[2]) < 1 or int(match[4]) < 1:
        raise CollectionError('invalid_source_sequence')
    return source_filename


def _digest(path: Path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _verify_image(path: Path, filename: str, expected_size=None):
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(path) as image:
            expected_format = 'PNG' if filename.lower().endswith('.png') else 'JPEG'
            if image.format != expected_format:
                raise CollectionError('image_format_mismatch')
            image.verify()
        with Image.open(path) as image:
            image.load()
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise CollectionError('invalid_image') from None
    if expected_size and path.stat().st_size != expected_size:
        raise CollectionError('image_size_mismatch')


def _record(post, attachment):
    try:
        file_id, sequence = str(attachment['atcflNo']), int(attachment['atcflSeq'])
        if not file_id or sequence < 1:
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        raise CollectionError('missing_attachment_identity') from None
    return {
        'post_id': str(post['imprtnDsstrSirnNo']),
        'post_ids': [str(post['imprtnDsstrSirnNo'])],
        'attachment_id': f'{file_id}:{sequence}', 'attachment_group_id': file_id,
        'attachment_sequence': sequence, 'board_title': post['imprtnDsstrSirnNm'],
        'source_filename': attachment.get('orgnlAtchFileNm') or '',
        'source_image_url': image_url(file_id, sequence),
        'source_size': attachment.get('atcflSz'),
        'title': None, 'filename': None, 'local_image_path': None,
        'collected_at': None, 'status': 'pending', 'reason': None,
    }


def _lookup_post(post, state, client, result, persist):
    post_id = str(post['imprtnDsstrSirnNo'])
    title = post['imprtnDsstrSirnNm']
    groups = list(dict.fromkeys(str(post[k]) for k in ('thmbAtcflNo', 'atcflNo') if post.get(k)))
    fingerprint = [title, post['frstRegDt'], groups, post.get('atcflNoCnt')]
    previous = state['posts'].get(post_id, {})
    if previous.get('fingerprint') == fingerprint and previous.get('lookup_complete'):
        return
    entry = {'title': title, 'registered_at': post['frstRegDt'].replace('.', '-'),
             'fingerprint': fingerprint, 'lookup_complete': False,
             'source_post': dict(post), 'attachment_ids': []}
    state['posts'][post_id] = entry
    persist()
    try:
        if not groups:
            raise CollectionError('no_attachment_group')
        for group in groups:
            attachments = client.list_files(group)
            if not attachments:
                raise CollectionError('empty_attachment_group')
            for attachment in attachments:
                if str(attachment.get('atcflNo')) != group:
                    raise CollectionError('attachment_group_mismatch')
                record = _record(post, attachment)
                key = record['attachment_id']
                entry['attachment_ids'].append(key)
                old = state['images'].get(key)
                if old:
                    if post_id not in old['post_ids']:
                        old['post_ids'].append(post_id)
                    if old['source_filename'] != record['source_filename']:
                        old['source_change_detected'] = True
                        if old['status'] not in {'downloaded', 'existing'}:
                            old.update(status='held', reason='attachment_name_changed')
                        entry['reason'] = 'attachment_name_changed'
                        result.errors.append({'post_id': post_id, 'code': entry['reason']})
                    continue
                if attachment.get('delYn') == 'Y':
                    record.update(status='ignored', reason='source_attachment_deleted')
                elif Path(record['source_filename']).suffix.lower() not in {'.png', '.jpg', '.jpeg'}:
                    record.update(status='ignored', reason='non_image_attachment')
                state['images'][key] = record
                persist()
        entry['lookup_complete'] = True
        entry.pop('error', None)
    except CollectionError as error:
        entry['error'] = str(error)
        result.errors.append({'post_id': post_id, 'code': str(error)})
    persist()


def _scan(client, state, since, until, max_pages, result, persist):
    # Lookup failures are retried even after their post leaves the overlap window.
    retried = set()
    for old in list(state['posts'].values()):
        if not old.get('lookup_complete') and old.get('source_post'):
            post = old['source_post']
            retried.add(str(post['imprtnDsstrSirnNo']))
            _lookup_post(post, state, client, result, persist)
    seen = set()
    page = 1
    while max_pages is None or page <= max_pages:
        previous_count = len(seen)
        rows, total = client.list_posts(page, since, until)
        if not rows and total > len(seen):
            raise CollectionError('incomplete_post_page')
        for post in rows:
            try:
                post_id = str(post['imprtnDsstrSirnNo'])
                title = post['imprtnDsstrSirnNm']
                registered = date.fromisoformat(post['frstRegDt'].replace('.', '-'))
                if (not post_id.isdigit() or not isinstance(title, str)
                        or not since <= registered <= until):
                    raise ValueError()
            except (KeyError, TypeError, ValueError, AttributeError):
                raise CollectionError('invalid_or_unfiltered_post') from None
            seen.add(post_id)
            result.discovered_posts += 1
            if post_id not in retried:
                _lookup_post(post, state, client, result, persist)
        if len(seen) >= total:
            return True
        # 페이지가 반복돼도 무제한 조회가 끝없이 이어지지 않게 확인합니다.
        if len(seen) == previous_count:
            raise CollectionError('incomplete_post_page')
        page += 1
    result.has_more = True
    result.errors.append({'code': 'page_budget_reached'})
    return False


def _publish(record, state, state_path, image_dir):
    target, stage = Path(record['local_image_path']), Path(record['staging_path'])
    if (target.parent.resolve() != image_dir.resolve() or stage.parent.resolve() != image_dir.resolve()
            or target.is_symlink() or stage.is_symlink()):
        raise CollectionError('unsafe_journal_path')
    if target.exists():
        if _digest(target) != record['sha256']:
            raise CollectionError('filename_collision')
    else:
        if not stage.is_file() or _digest(stage) != record['sha256']:
            raise CollectionError('staged_image_missing_or_changed')
        try:
            os.link(stage, target)  # Exclusive publish: never replace an existing file.
        except FileExistsError:
            raise CollectionError('filename_collision') from None
    directory = os.open(image_dir, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    record.update(status='downloaded', reason=None)
    save_state(state_path, state)
    # If a crash occurs before cleanup, the journal still identifies the owned temp.
    if stage.is_file() and _digest(stage) == record['sha256']:
        stage.unlink()
    record.pop('staging_path', None)
    save_state(state_path, state)


def _process(client, state, state_path, image_dir, index, db_ready, max_downloads, now, result):
    attempts = 0
    local_names = {normalized_name(p.name): p for p in image_dir.iterdir() if p.is_file()}
    reserved = {}
    for key, record in state['images'].items():
        name = record.get('filename')
        if name:
            reserved.setdefault(normalized_name(name), key)
    for key, record in state['images'].items():
        if record.get('source_change_detected'):
            continue
        if record['status'] in {'ignored', 'existing'}:
            result.existing_count += record['status'] == 'existing'
            continue
        if record['status'] == 'staged':
            try:
                _publish(record, state, state_path, image_dir)
                result.downloaded.append(dict(record))
            except CollectionError as error:
                record.update(status='held', reason=str(error))
                save_state(state_path, state)
            continue
        if record['status'] == 'downloaded':
            target = Path(record['local_image_path'])
            if target.is_file() and not target.is_symlink() and _digest(target) == record['sha256']:
                result.existing_count += 1
                continue
            # A missing file may be retried. Changed local bytes must never be overwritten.
            if target.exists():
                record.update(status='held', reason='downloaded_file_changed')
                save_state(state_path, state)
                continue
            record.update(status='failed', reason='downloaded_file_missing')
        if key in index.keys or record['source_image_url'] in index.urls:
            record.update(status='existing', reason='existing_json_or_db', collected_at=None)
            save_state(state_path, state)
            result.existing_count += 1
            continue
        try:
            filename = resolve_filename(record['source_filename'], record['board_title'])
            title = Path(filename).stem
            record.update(filename=filename, title=title, local_image_path=str(image_dir / filename))
            name_key = normalized_name(filename)
            if normalized_name(title) in index.titles:
                raise CollectionError('ambiguous_existing_title')
            if reserved.get(name_key, key) != key:
                raise CollectionError('filename_collision')
            reserved[name_key] = key
            if name_key in local_names:
                raise CollectionError('unowned_local_file')
        except CollectionError as error:
            record.update(status='held', reason=str(error))
            save_state(state_path, state)
            continue
        if not db_ready:
            record.update(status='blocked', reason='db_duplicate_check_unavailable')
            save_state(state_path, state)
            continue
        if max_downloads is not None and attempts >= max_downloads:
            record.update(status='pending', reason='download_budget_reached')
            result.has_more = True
            save_state(state_path, state)
            continue
        attempts += 1
        record.update(status='pending', reason=None)
        save_state(state_path, state)
        fd, temporary = tempfile.mkstemp(prefix='.kosha-', suffix='.part', dir=image_dir)
        os.close(fd)
        stage = Path(temporary)
        try:
            client.download(record['source_image_url'], stage)
            _verify_image(stage, filename, record.get('source_size'))
        except CollectionError as error:
            stage.unlink(missing_ok=True)
            record.update(status='failed', reason=str(error), collected_at=None)
            save_state(state_path, state)
            continue
        # Durable intent comes before publishing the final filename.
        record.update(status='staged', staging_path=str(stage), sha256=_digest(stage),
                      size_bytes=stage.stat().st_size, collected_at=now().isoformat())
        save_state(state_path, state)
        try:
            _publish(record, state, state_path, image_dir)
            local_names[normalized_name(filename)] = Path(record['local_image_path'])
            result.downloaded.append(dict(record))
        except CollectionError as error:
            record.update(status='held', reason=str(error))
            save_state(state_path, state)


def collect_sirens(*, client=None, image_dir=IMAGE_DIR, state_path=STATE_PATH,
                   existing_json=EXISTING_JSON, db_reader=read_db_snapshot,
                   max_downloads=None, max_pages=3, now=None) -> CollectionResult:
    """Collect only images; return new completed records for later OCR/DB stages.

    Persistent pending/failed records are retried independently of the date cursor.
    DB failure permits discovery but blocks any new download.
    """
    if (
        max_downloads is not None and (type(max_downloads) is not int or max_downloads < 0)
        or max_pages is not None and (type(max_pages) is not int or not 1 <= max_pages <= 100)
    ):
        raise ValueError('수집 예산을 확인하세요.')
    client = client or KoshaClient()
    now = now or (lambda: datetime.now(ZoneInfo('Asia/Seoul')))
    image_dir, state_path, existing_json = Path(image_dir), Path(state_path), Path(existing_json)
    result = CollectionResult()
    try:
        with locked_state(state_path):
            state = read_state(state_path)
            try:
                db_rows = db_reader()
                result.db_status = 'read_only_ok'
            except CollectionError as error:
                db_rows = []
                result.errors.append({'code': str(error)})
            index = ExistingIndex.load(existing_json, db_rows)
            today = now().date()
            initial = date.fromisoformat(state.setdefault('initial_since', (index.latest_date or today).isoformat()))
            watermark = date.fromisoformat(state.get('watermark_date', initial.isoformat()))
            since = max(initial, watermark - timedelta(days=2))
            if since > today:
                raise CollectionError('future_existing_data_date')
            persist = lambda: save_state(state_path, state)
            persist()
            try:
                complete = _scan(client, state, since, today, max_pages, result, persist)
                if complete:
                    state['watermark_date'] = today.isoformat()
                    persist()
            except CollectionError as error:
                result.errors.append({'code': str(error)})
            image_dir.mkdir(parents=True, exist_ok=True)
            _process(client, state, state_path, image_dir, index,
                     result.db_status == 'read_only_ok', max_downloads, now, result)
            result.failed = [dict(r) for r in state['images'].values() if r['status'] == 'failed']
            result.held = [dict(r) for r in state['images'].values() if r['status'] in {'held', 'blocked', 'pending'}]
            if result.downloaded:
                result.status = 'partial' if result.failed or result.held or result.errors else 'success'
            elif result.failed or result.errors:
                result.status = 'failed'
            elif result.held:
                result.status = 'deferred'
    except (CollectionError, OSError, ValueError, KeyError, TypeError) as error:
        result.status = 'failed'
        result.errors.append({'code': str(error) if isinstance(error, CollectionError) else type(error).__name__})
    result.requests_made = getattr(client, 'requests_made', 0)
    return result


def get_downloaded_images(state_path=STATE_PATH) -> list[dict]:
    """Read completed, intact image records without invoking downstream services."""
    state = read_state(Path(state_path))
    return [dict(r) for r in state['images'].values()
            if r['status'] == 'downloaded' and Path(r['local_image_path']).is_file()
            and not Path(r['local_image_path']).is_symlink()
            and _digest(Path(r['local_image_path'])) == r['sha256']]
