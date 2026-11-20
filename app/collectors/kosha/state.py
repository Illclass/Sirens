"""Single-writer collection journal with atomic durable JSON replacement."""
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from app.collectors.kosha.client import CollectionError


@contextmanager
def locked_state(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CollectionError('collector_already_running') from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def read_state(path: Path) -> dict:
    if not path.exists():
        return {'version': 1, 'posts': {}, 'images': {}}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        if (not isinstance(data, dict) or data.get('version') != 1
                or not isinstance(data['posts'], dict) or not isinstance(data['images'], dict)):
            raise ValueError()
        statuses = {'pending', 'blocked', 'held', 'failed', 'staged', 'downloaded', 'existing', 'ignored'}
        for post in data['posts'].values():
            if not isinstance(post, dict) or type(post.get('lookup_complete')) is not bool:
                raise ValueError()
        for key, record in data['images'].items():
            if (not isinstance(record, dict) or record.get('attachment_id') != key
                    or record.get('status') not in statuses
                    or not isinstance(record.get('post_ids'), list)
                    or not isinstance(record.get('source_filename'), str)
                    or not isinstance(record.get('source_image_url'), str)):
                raise ValueError()
        return data
    except (ValueError, KeyError, TypeError):
        raise CollectionError('invalid_state_preserved') from None


def save_state(path: Path, state: dict):
    fd, name = tempfile.mkstemp(prefix='.collection-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)
