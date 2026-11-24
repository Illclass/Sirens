"""구조화 JSON을 청킹하고 기존 버전과 함께 저장"""
import argparse
import hashlib
import json
import os
from pathlib import Path

from app.collectors.moel.state import save_state
from app.documents.chunkers.press import chunk_document
from app.paths import PROJECT_ROOT


DATA_DIR = PROJECT_ROOT / "data/moel/press"


def preserve_file(path):
    """기존 결과를 내용 해시별로 보존하고 현재 경로를 비웁니다"""

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    backup = path.parent / "revisions" / path.stem / f"{digest}{path.suffix}"
    backup.parent.mkdir(parents=True, exist_ok=True)

    try:
        os.link(path, backup)
    except FileExistsError:
        if backup.read_bytes() != path.read_bytes():
            raise ValueError("기존 버전 보존 파일의 내용이 다릅니다.") from None

    path.unlink()

    return backup


def process_document(structured_path, article):
    structured = json.loads(Path(structured_path).read_text(encoding="utf-8"))
    result = chunk_document(structured, article)
    output = DATA_DIR / "chunks" / result["external_id"] / f"{result['attachment_file_id']}.json"

    if output.exists():
        try:
            if json.loads(output.read_text(encoding="utf-8")) == result:
                return output
        except ValueError:
            pass

        preserve_file(output)

    save_state(output, result)

    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("structured_path")
    parser.add_argument("article_path")
    args = parser.parse_args(argv)
    article = json.loads(Path(args.article_path).read_text(encoding="utf-8"))
    print("청크 JSON:", process_document(args.structured_path, article))


if __name__ == "__main__":
    main()
