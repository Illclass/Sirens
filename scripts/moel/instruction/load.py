"""훈령·예규·고시 원본과 검증된 첨부 청크를 적재."""
import hashlib
from datetime import date

from app.collectors.moel.instruction import BOARD_URL, DEFAULT_ROOT
from app.documents.chunkers.instruction import chunk_document
from scripts.moel.law_cli import batch_main
from scripts.moel.law_load import load_document, read_post
from scripts.moel.law_load import run_load as load_documents


BOARD = "instruction"
FEED = {
    "code": "MOEL_INSTRUCTION", "organization": "MOEL", "name": "고용노동부 훈령·예규·고시",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}


def expected_chunks(structured, _attachment):
    return chunk_document(structured, {key: structured.get(key) for key in ("title", "registered_at")})


def load_article(root, path, connection, *, settings=None, client=None, storage_keys=None, pipeline_version=None):
    post, payload = read_post(path)
    metadata = {key: post[key] for key in ("law_type", "rule_number", "department", "contact_name", "contact_phone")
                if post.get(key) is not None}
    if pipeline_version is not None:
        metadata["pipeline_version"] = pipeline_version
    article = {
        "external_id": post["post_id"], "source_url": post["source_url"], "title": post["title"],
        "source_category": post.get("law_type"), "document_kind": "law_instruction",
        "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": post.get("body"), "raw_payload": post, "payload_hash": hashlib.sha256(payload).hexdigest(),
        "metadata": metadata,
    }
    return load_document(
        root, post, article, FEED, connection, board=BOARD, expected_chunks=expected_chunks,
        settings=settings, client=client, storage_keys=storage_keys,
    )


def run_load(root=DEFAULT_ROOT, post_id=None, connection=None):
    return load_documents(root, post_id, connection, load_article)


def main():
    return batch_main(run_load, DEFAULT_ROOT, __doc__, redact_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
