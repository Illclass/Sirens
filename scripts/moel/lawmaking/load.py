"""입법·행정예고 원본을 S3에 보관하고 게시물·청크를 DB에 적재"""
import argparse
import hashlib
import json
from datetime import date
from pathlib import Path

from app.collectors.moel.law_board import attachment_path, verify_attachment
from app.collectors.moel.lawmaking import BOARD_URL, DEFAULT_ROOT
from app.db.moel.lawmaking import upsert_legal_notice
from app.documents.chunkers.lawmaking import chunk_document
from scripts.moel.law_load import load_document, read_file, read_post
from scripts.moel.law_load import run_load as load_documents
from scripts.moel.lawmaking.structure import notice_descriptions, notice_paragraphs, notice_submissions, pdf_layout_sources


FEED = {
    "code": "MOEL_LAWMAKING", "organization": "MOEL", "name": "고용노동부 입법·행정예고",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}


def notice_documents(root, post, notice):
    documents = [[post.get("body") or ""]]
    indexed = {item["file_id"]: item for item in post["attachments"]}

    for item in notice["attachments"]:
        if item["structured_path"] is None:
            continue

        file_id = item["attachment_file_id"]
        relative = Path("structured", post["post_id"], f"{file_id}.json")
        if item["structured_path"] != str(relative):
            raise ValueError("예고 첨부의 구조화 경로가 올바르지 않습니다.")

        original = indexed[file_id]
        document = json.loads(read_file(root / relative))
        if (document["external_id"] != post["post_id"] or document["attachment_file_id"] != file_id
                or document["source_sha256"] != original["sha256"]
                or document["attachment_source_url"] != original["source_url"]):
            raise ValueError("예고 첨부의 구조화 출처가 수집 기록과 다릅니다.")

        paragraphs = notice_paragraphs(document, item["roles"])
        if not paragraphs:
            continue

        source = attachment_path(root, post["post_id"], original)
        verify_attachment(source, original["sha256"])
        if document["source_format"] == "pdf":
            paragraphs = pdf_layout_sources(source, document)

        documents.append([text for text, _ in paragraphs])

    return documents


def load_article(root, path, connection, *, settings=None, client=None, storage_keys=None, pipeline_version=None):
    post, payload = read_post(path)
    post_id = post["post_id"]
    notice = json.loads(read_file(root / "notices" / f"{post_id}.json"))

    if (notice.get("notice_kind") not in {"입법", "행정"}
            or any(notice.get(key) != post[key]
                   for key in ("post_id", "notice_kind", "source_url", "title", "registered_at"))):
        raise ValueError("예고 정보가 수집 기록의 게시물과 다릅니다.")

    manifest = notice["attachments"]
    attachments = {item["attachment_file_id"]: item for item in manifest}
    sources = {item["file_id"]: item["source_url"] for item in post["attachments"]}

    if (len(attachments) != len(manifest)
            or sources != {key: item["source_url"] for key, item in attachments.items()}):
        raise ValueError("예고 첨부 목록이 수집 기록과 다릅니다.")

    def expected_chunks(structured, attachment):
        file_id = attachment["file_id"]
        item = attachments[file_id]

        if item["structured_path"] != str(Path("structured", post_id, f"{file_id}.json")):
            raise ValueError("예고 첨부의 구조화 경로가 올바르지 않습니다.")

        return chunk_document(structured, notice, item)

    documents = notice_documents(root, post, notice)
    article = {
        "external_id": post_id, "source_url": post["source_url"], "title": post["title"],
        "source_category": post["notice_kind"],
        "document_kind": "law_notice", "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": post.get("body"), "raw_payload": post, "payload_hash": hashlib.sha256(payload).hexdigest(),
        "metadata": {
            **{key: post[key] for key in ("department", "contact_name", "contact_phone") if post.get(key) is not None},
            **{key: notice.get(key) for key in ("notice_kind", "notice_number", "opinion_deadline",
                                               "opinion_deadline_time", "opinion_deadline_sources")},
        },
        **notice_descriptions(documents),
        **notice_submissions(documents),
    }
    if pipeline_version is not None:
        article["metadata"]["pipeline_version"] = pipeline_version

    return load_document(
        root, post, article, FEED, connection, board="lawmaking", expected_chunks=expected_chunks,
        save_details=upsert_legal_notice, settings=settings, client=client, storage_keys=storage_keys,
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
