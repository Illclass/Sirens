"""입법·행정예고 원본을 S3에 보관하고 게시물·청크를 DB에 적재"""
import hashlib
import json
from datetime import date
from pathlib import Path

from app.collectors.moel.law_board import (
    attachment_format, attachment_path, read_file, stored_post_body, verify_attachment,
)
from app.collectors.moel.lawmaking import BOARD_URL, DEFAULT_ROOT
from app.db.moel.lawmaking import upsert_legal_notice
from app.documents.chunkers.lawmaking import chunk_document
from app.documents.hwp_text import read_hwp_paragraphs
from scripts.moel.law_common.cli import batch_main
from scripts.moel.law_common.load_post import load_document, read_post
from scripts.moel.law_common.load_post import run_load as load_documents
from scripts.moel.lawmaking.structure import (
    document_text, is_notice_text, notice_descriptions, notice_paragraphs, notice_submissions, pdf_layout_sources,
    repeal_clause,
)


FEED = {
    "code": "MOEL_LAWMAKING", "organization": "MOEL", "name": "고용노동부 입법·행정예고",
    "dataset_type": "LAW", "list_url": BOARD_URL,
}


def notice_documents(root, post, notice, *, alternates=None, legacy=None, repeal_drafts=None):
    documents = [[post.get("body") or ""]]
    indexed = {item["file_id"]: item for item in post["attachments"]}

    for item in notice["attachments"]:
        file_id = item["attachment_file_id"]
        original = indexed[file_id]

        if item["structured_path"] is None:
            if legacy is not None and Path(original["filename"]).suffix.lower() in {".hwp", ".hwpx"}:
                source = attachment_path(root, post["post_id"], original, board="lawmaking")

                if source.is_file() and attachment_format(source, original["filename"]) == ".hwp":
                    verify_attachment(source, original["sha256"])

                    texts = read_hwp_paragraphs(source)

                    if texts and ("notice" in item["roles"] or is_notice_text("\n".join(texts))):
                        legacy.append(texts)
                    elif texts and repeal_drafts is not None and "폐지" in original["filename"]:
                        repeal_drafts.append(texts)

            continue

        relative = Path("structured", post["post_id"], f"{file_id}.json")

        if item["structured_path"] != str(relative):
            raise ValueError("예고 첨부의 구조화 경로가 올바르지 않습니다.")

        document = json.loads(read_file(root / relative))

        if (document["external_id"] != post["post_id"] or document["attachment_file_id"] != file_id
                or document["source_sha256"] != original["sha256"]
                or document["attachment_source_url"] != original["source_url"]):
            raise ValueError("예고 첨부의 구조화 출처가 수집 기록과 다릅니다.")

        paragraphs = notice_paragraphs(document, item["roles"])

        if document["source_format"] == "pdf":
            source = attachment_path(root, post["post_id"], original, board="lawmaking")
            verify_attachment(source, original["sha256"])
            layout = list(pdf_layout_sources(source, document))

            if paragraphs or is_notice_text("\n".join(text for text, _ in layout)):
                paragraphs = layout

        if not paragraphs:
            if alternates is not None:
                texts = [text for text, _ in document_text(document)]
                alternates.append(texts)

                if repeal_drafts is not None and "폐지" in original["filename"]:
                    repeal_drafts.append(texts)

            continue

        if document["source_format"] != "pdf":
            source = attachment_path(root, post["post_id"], original, board="lawmaking")
            verify_attachment(source, original["sha256"])

        documents.append([text for text, _ in paragraphs])

    return documents


def notice_detail_fields(root, post, notice):
    alternates, legacy = [], []
    repeal_drafts = [] if "폐지" in post["title"] else None
    documents = notice_documents(root, post, notice, alternates=alternates, legacy=legacy, repeal_drafts=repeal_drafts)
    fields = notice_descriptions(documents)
    supplemental = notice_descriptions(alternates)
    legacy_fields = notice_descriptions(legacy)
    fields = {key: value or legacy_fields[key] or supplemental[key] for key, value in fields.items()}

    if not fields["major_changes"] and repeal_drafts:
        fields["major_changes"] = repeal_clause(repeal_drafts)

    return {**fields, **notice_submissions(documents)}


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

    body = stored_post_body(root, post)
    article = {
        "external_id": post_id, "source_url": post["source_url"], "title": post["title"],
        "source_category": post["notice_kind"],
        "document_kind": "law_notice", "published_date": date.fromisoformat(post["registered_at"].replace(".", "-")),
        "body_text": body, "raw_payload": post, "payload_hash": hashlib.sha256(payload).hexdigest(),
        "metadata": {
            **{key: post[key] for key in ("department", "contact_name", "contact_phone") if post.get(key) is not None},
            **{key: notice.get(key) for key in ("notice_kind", "notice_number", "opinion_deadline",
                                               "opinion_deadline_time", "opinion_deadline_sources")},
        },
        **notice_detail_fields(root, {**post, "body": body}, notice),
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
    return batch_main(run_load, DEFAULT_ROOT, __doc__, redact_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
