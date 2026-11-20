import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .client import CollectionError


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}

    # 손상된 상태를 빈 상태로 취급하면 이전 수집 기록을 잃게 됨
    state = json.loads(path.read_text(encoding="utf-8"))

    if not isinstance(state, dict):
        raise ValueError("수집 상태 파일의 형식이 올바르지 않습니다.")

    return state


def save_state(path: Path, state: dict):
    path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent,
        prefix=path.name + ".", suffix=".tmp", delete=False,
    ) as f:
        temp_path = Path(f.name)

        try:
            json.dump(state, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())

        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise

    try:
        temp_path.replace(path)

    finally:
        temp_path.unlink(missing_ok=True)


@contextmanager
def collection_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)

        except BlockingIOError:
            raise RuntimeError("이미 다른 고용노동부 수집 작업이 실행 중입니다.") from None

        try:
            yield

        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.moel-', suffix='.tmp')

    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(value, out, ensure_ascii=False, indent=2)
            out.write('\n')
            out.flush()
            os.fsync(out.fileno())

        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@contextmanager
def locked(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.with_suffix('.lock').open('a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise CollectionError('collector_already_running') from None

        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def read_state(path: Path, *, board="revision"):
    if not path.exists() or not path.read_text(encoding='utf-8').strip():
        return {'version': 1, 'board': board, 'baseline_ids': [], 'posts': {}}

    try:
        state = json.loads(path.read_text(encoding='utf-8'))
        assert state['version'] == 1 and state['board'] == board
        assert isinstance(state['baseline_ids'], list) and isinstance(state['posts'], dict)
        assert all(isinstance(key, str) and key.isdigit() and isinstance(value, dict)
                   and value.get('status') in {'pending', 'complete', 'failed'}
                   for key, value in state['posts'].items())
        assert all(key in state['posts'] for key in state['baseline_ids'])

        return state
    except (ValueError, KeyError, TypeError, AssertionError):
        raise CollectionError('invalid_state_preserved') from None
