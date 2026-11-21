"""제·개정 법령 원본을 S3에 보관하고 게시물·청크를 DB에 적재"""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

from app.collectors.moel.revision import BOARD_URL, DEFAULT_ROOT
from app.documents.chunkers.revision import chunk_document
from scripts.moel.law_load import load_document, numeric_id, read_post
from scripts.moel.law_load import run_load as load_documents


FEED = {
    "code": "MOEL_REVISION", "organization": "MOEL", "name": "고용노동부 최근 제·개정 법령",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}


def expected_chunks(structured, attachment):
    return chunk_document(structured, {key: structured.get(key) for key in ("title", "registered_at")})


def load_article(root, path, connection, *, settings=None, client=None, storage_keys=None, pipeline_version=None):
    post, payload = read_post(path)
    article = {
        "external_id": post["post_id"], "source_url": post["source_url"], "title": post["title"],
        "source_category": post.get("law_type"),
        "document_kind": "law_revision", "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": post.get("body"), "raw_payload": post, "payload_hash": hashlib.sha256(payload).hexdigest(),
        "metadata": {key: post[key] for key in ("law_type", "department", "contact_name", "contact_phone")
                     if post.get(key) is not None},
    }
    if pipeline_version is not None:
        article["metadata"]["pipeline_version"] = pipeline_version

    return load_document(
        root, post, article, FEED, connection, board="revision", expected_chunks=expected_chunks,
        settings=settings, client=client, storage_keys=storage_keys,
    )


def run_load(root=DEFAULT_ROOT, post_id=None, connection=None):
    return load_documents(root, post_id, connection, load_article)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("post_id", nargs="?", help="생략하면 수집된 전체 게시물 처리")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()

    try:
        result = run_load(args.data_dir, args.post_id)
    except Exception as error:
        print(json.dumps({"error": type(error).__name__}, ensure_ascii=False))
        return 1

    print(json.dumps(result, ensure_ascii=False, indent=2))

    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
