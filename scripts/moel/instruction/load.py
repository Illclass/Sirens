"""훈령·예규·고시 원본과 검증된 첨부 청크를 적재."""
import argparse
import hashlib
from datetime import date
from functools import partial
from pathlib import Path

from app.collectors.moel.instruction import BOARD_URL, DEFAULT_ROOT
from app.collectors.moel.law_board import AttachmentIntegrityError, stored_post_body
from app.collectors.moel.state import locked
from app.documents.chunkers.instruction import chunk_document
from app.documents.instruction_legacy import LEGACY_EXTRACTION_VERSIONS
from scripts.moel.instruction.structure import PDF_VERSION
from scripts.moel.law_common.structure_attachment import HWPX_VERSION
from scripts.moel.law_common.cli import print_result
from scripts.moel.law_common.load_post import load_document, read_post
from scripts.moel.law_common.load_post import run_load as load_documents


BOARD = "instruction"
FEED = {
    "code": "MOEL_INSTRUCTION", "organization": "MOEL", "name": "고용노동부 훈령·예규·고시",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}


def expected_chunks(structured, attachment, *, post):
    versions = {".pdf": PDF_VERSION, ".hwpx": HWPX_VERSION, **LEGACY_EXTRACTION_VERSIONS}
    version = versions["." + structured["source_format"]]
    expected = {"title": post["title"], "registered_at": post["registered_at"],
                "original_filename": attachment["filename"], "extraction_version": version}

    if any(structured.get(key) != value for key, value in expected.items()):
        raise ValueError("첨부 구조화 결과와 현재 수집 기록 또는 추출 버전이 다릅니다.")

    return chunk_document(structured, {key: structured.get(key) for key in ("title", "registered_at")})


def load_article(root, path, connection, *, settings=None, client=None, storage_keys=None, pipeline_version=None,
                 expected_post_sha256=None, archive_originals=True):
    post, payload = read_post(path)
    payload_hash = hashlib.sha256(payload).hexdigest()

    if expected_post_sha256 is not None and payload_hash != expected_post_sha256:
        raise AttachmentIntegrityError("처리 중 게시물 수집 기록이 변경됐습니다.")

    metadata = {key: post[key] for key in ("law_type", "department", "contact_name", "contact_phone")
                if post.get(key) is not None}

    if "rule_number" in post:
        metadata["rule_number"] = post["rule_number"]

    if pipeline_version is not None:
        metadata["pipeline_version"] = pipeline_version

    article = {
        "external_id": post["post_id"], "source_url": post["source_url"], "title": post["title"],
        "source_category": post.get("law_type"), "document_kind": "law_instruction",
        "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": stored_post_body(root, post), "raw_payload": post, "payload_hash": payload_hash,
        "metadata": metadata,
    }
    return load_document(
        root, post, article, FEED, connection, board=BOARD, expected_chunks=partial(expected_chunks, post=post),
        settings=settings, client=client, storage_keys=storage_keys, archive_originals=archive_originals,
    )


def run_load(root=DEFAULT_ROOT, post_id=None, connection=None, *, archive_originals=True):
    root = Path(root).resolve()
    with locked(root / "pipeline" / "state.json"), locked(root / "collection" / "state.json"):
        return load_documents(root, post_id, connection, partial(load_article, archive_originals=archive_originals))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 전체 게시물 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--without-s3", action="store_true", help="원본 다운로드 URL과 SHA-256으로 적재")
    args = parser.parse_args()

    try:
        result = run_load(args.data_dir, args.post_id, archive_originals=not args.without_s3)
    except Exception as error:
        print_result({"error": type(error).__name__})
        return 1

    print_result(result)
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
