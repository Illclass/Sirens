"""제·개정 법령 원본을 S3에 보관하고 게시물·청크를 DB에 적재"""
import hashlib
from datetime import date

from app.collectors.moel.law_board import stored_post_body
from app.collectors.moel.revision import BOARD_URL, DEFAULT_ROOT
from app.db.moel.revision import upsert_publication
from app.documents.chunkers.revision import chunk_document
from scripts.moel.law_common.cli import batch_main
from scripts.moel.law_common.load_post import load_document, read_post
from scripts.moel.law_common.load_post import run_load as load_documents
from scripts.moel.revision.publication import publication_details


FEED = {
    "code": "MOEL_REVISION", "organization": "MOEL", "name": "고용노동부 최근 제·개정 법령",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}


def expected_chunks(structured, attachment):
    return chunk_document(structured, {key: structured.get(key) for key in ("title", "registered_at")})


def load_article(root, path, connection, *, settings=None, client=None, storage_keys=None, pipeline_version=None):
    post, payload = read_post(path)
    body = stored_post_body(root, post)
    article = {
        "external_id": post["post_id"], "source_url": post["source_url"], "title": post["title"],
        "source_category": post.get("law_type"),
        "document_kind": "law_revision", "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": body, "raw_payload": post, "payload_hash": hashlib.sha256(payload).hexdigest(),
        "publication_details": publication_details(root, post, body),
        "metadata": {key: post[key] for key in ("law_type", "department", "contact_name", "contact_phone")
                     if post.get(key) is not None},
    }

    if pipeline_version is not None:
        article["metadata"]["pipeline_version"] = pipeline_version

    return load_document(
        root, post, article, FEED, connection, board="revision", expected_chunks=expected_chunks,
        save_details=upsert_publication, settings=settings, client=client, storage_keys=storage_keys,
    )


def run_load(root=DEFAULT_ROOT, post_id=None, connection=None):
    return load_documents(root, post_id, connection, load_article)


def main():
    return batch_main(run_load, DEFAULT_ROOT, __doc__, redact_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
