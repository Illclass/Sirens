import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def load_state(path: Path) -> dict:
    if not path.exists():
        return {}

    # 손상된 상태를 빈 상태로 취급하면 이전 수집 기록을 잃게 됩니다.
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
