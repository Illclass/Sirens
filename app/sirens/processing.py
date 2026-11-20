"""사이렌 처리 결과를 원자적으로 저장하고 단계별 재시도를 제한합니다."""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path


class RecordError(ValueError):
    """비밀정보 없이 기록할 수 있는 건별 검증 실패 코드입니다."""


def save_json(path: Path, data: dict | list):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=f".{path.stem}-", suffix=".tmp", delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(data, temporary, ensure_ascii=False, indent=2)
            temporary.flush()
            os.fsync(temporary.fileno())

        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def validate_attempts(max_attempts):
    if type(max_attempts) is not int or max_attempts < 1:
        raise ValueError("재시도 한도는 1 이상의 정수여야 합니다.")


class FailureHistory:
    def __init__(self, path: Path, max_attempts=3, *, retry_failed=False):
        validate_attempts(max_attempts)

        self.path = path
        self.max_attempts = max_attempts
        self.retry_failed = retry_failed
        self.records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(self.records, dict) or any(
            not isinstance(row, dict)
            or type(row.get("attempts")) is not int
            or row["attempts"] < 1
            or not isinstance(row.get("fingerprint"), str)
            for row in self.records.values()
        ):
            raise ValueError("실패 이력 파일이 손상되었습니다. 파일을 확인하세요.")

    def held(self, key, fingerprint):
        row = self.records.get(key, {})

        return bool(
            not self.retry_failed
            and row.get("fingerprint") == fingerprint
            and row.get("attempts", 0) >= self.max_attempts
        )

    def fail(self, key, fingerprint, stage, error):
        previous = self.records.get(key, {})
        attempts = previous.get("attempts", 0) if previous.get("fingerprint") == fingerprint else 0

        row = {
            "fingerprint": fingerprint,
            "attempts": attempts + 1,
            "stage": stage,
            # 드라이버·API 예외 원문은 URL·인증정보를 포함할 수 있습니다.
            "reason": str(error) if isinstance(error, RecordError) else f"{stage}_failed",
            "error_type": type(error).__name__,
            "last_failed_at": datetime.now(timezone.utc).isoformat(),
        }

        self.records[key] = row
        save_json(self.path, self.records)

        return row

    def clear(self, key):
        if key in self.records:
            del self.records[key]
            save_json(self.path, self.records)


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
