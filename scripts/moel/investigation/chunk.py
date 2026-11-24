"""재해조사보고서 구조화 결과를 검증하고 청킹."""
import json

from app.collectors.moel.investigation import local_path, pdf_sha256, report_original
from app.collectors.moel.state import write_json
from app.documents.chunkers.investigation import chunk_document
from app.documents.pdf.moel.investigation import VERSION as STRUCTURE_VERSION


def read_structured(root, post, attachment, *, restore_missing=True):
    post_id = post["post_id"]
    file_id = attachment["file_id"]
    source = report_original(root, post_id, attachment, restore_missing=restore_missing)

    if pdf_sha256(source) != attachment["sha256"]:
        raise ValueError(f"첨부 SHA-256 불일치: {post_id}/{file_id}")

    path = local_path(root, "structured", post_id, f"{file_id}.json")
    structured = json.loads(path.read_text(encoding="utf-8"))

    if (
        not isinstance(structured, dict)
        or structured.get("version") != STRUCTURE_VERSION
        or structured.get("post") != post
        or structured.get("attachment") != attachment
    ):
        raise ValueError(f"현재 수집본을 다시 구조화하세요: {post_id}/{file_id}")

    return structured


def process_document(root, structured):
    result = chunk_document(structured)

    if not result["chunks"]:
        warnings = ", ".join(result["warnings"])
        detail = f" ({warnings})" if warnings else ""
        raise ValueError(f"본문 청크가 없습니다{detail}.")

    post_id = result["post"]["post_id"]
    file_id = result["attachment"]["file_id"]
    target = local_path(root, "chunks", post_id, f"{file_id}.json")
    write_json(target, result)
    return result


if __name__ == "__main__":
    from scripts.moel.investigation.run import main

    raise SystemExit(main("chunk"))
