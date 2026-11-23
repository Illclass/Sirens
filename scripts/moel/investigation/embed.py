"""재해조사보고서의 검증된 청크를 로컬 벡터 파일로 저장."""
import argparse
import hashlib
import json
from functools import partial
from pathlib import Path

from openai import OpenAIError

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import DEFAULT_ROOT, local_path, read_post
from app.collectors.moel.state import locked
from app.documents.chunkers.investigation import chunk_document
from scripts.moel.investigation.chunk import read_structured
from scripts.moel.embed_chunks import run_embed as embed_documents


def prepare_document(root, path, document, *, restore_missing=True):
    post_id, file_id = path.parent.name, path.stem

    try:
        post = read_post(root, post_id)
        attachment = next((item for item in post["attachments"] if item["file_id"] == file_id), None)

        if attachment is None:
            raise ValueError("현재 수집 기록에 해당 첨부가 없습니다.")

        metadata = {key: value for key, value in post.items() if key != "attachments"}
        structured = read_structured(root, metadata, attachment, restore_missing=restore_missing)
    except CollectionError as error:
        raise ValueError(str(error)) from None

    expected = chunk_document(structured)

    if document != expected:
        raise ValueError("청크가 현재 구조화 결과와 다릅니다.")

    payload = json.dumps(structured, ensure_ascii=False, sort_keys=True).encode("utf-8")
    chunks = [
        {"chunk_id": item["chunk_id"], "text": item["chunk_text"]}
        for item in expected["chunks"]
    ]

    return {
        "external_id": post_id,
        "attachment_file_id": file_id,
        "chunk_version": expected["version"],
        "input_hash": hashlib.sha256(payload).hexdigest(),
        "chunk_count": len(chunks),
        "chunks": chunks,
    }


def run_embed(root=DEFAULT_ROOT, post_id=None, *, restore_missing=True):
    root = Path(root).resolve()
    with locked(local_path(root, "collection", "investigation.json")):
        return embed_documents(root, post_id, prepare_document=partial(prepare_document, root, restore_missing=restore_missing))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 전체 청크 파일 처리")
    parser.add_argument("--data-dir", "--root", dest="root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--without-s3", action="store_true", help="로컬 원본만 사용")
    args = parser.parse_args()

    try:
        result = run_embed(args.root, args.post_id, restore_missing=not args.without_s3)
    except (OSError, ValueError, CollectionError, OpenAIError) as error:
        print(json.dumps({"error": type(error).__name__}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
