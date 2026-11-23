"""재해조사보고서 PDF 구조화."""
from app.collectors.moel.investigation import local_path, pdf_sha256, report_original
from app.collectors.moel.state import write_json
from app.documents.pdf.moel.investigation import structure_pdf


def process_attachment(root, post, attachment, *, restore_missing=True):
    post_id = post["post_id"]
    file_id = attachment["file_id"]
    source = report_original(root, post_id, attachment, restore_missing=restore_missing)

    if pdf_sha256(source) != attachment["sha256"]:
        raise ValueError(f"첨부 SHA-256 불일치: {post_id}/{file_id}")

    structured = {
        **structure_pdf(source, post),
        "post": post,
        "attachment": attachment,
    }
    target = local_path(root, "structured", post_id, f"{file_id}.json")
    write_json(target, structured)
    return structured


if __name__ == "__main__":
    from scripts.moel.investigation.run import main

    raise SystemExit(main("structure"))
