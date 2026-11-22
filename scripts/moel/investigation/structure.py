"""재해조사보고서 PDF 구조화."""
from app.collectors.moel.investigation import local_path, original_path, pdf_sha256
from app.collectors.moel.state import write_json
from app.documents.pdf.moel.investigation import structure_pdf


def process_attachment(root, post, attachment):
    post_id = post["post_id"]
    file_id = attachment["file_id"]
    source = original_path(root, post_id, file_id)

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
