"""저장된 보도자료·청크·임베딩 JSON을 검증하여 DB에 적재"""
import argparse
import hashlib
import json
import mimetypes
from pathlib import Path

from app.collectors.html import body_from_snapshot
from app.collectors.moel.archives import restore_attachment
from app.collectors.moel.client import is_valid_file
from app.collectors.moel.press import BODY_SELECTOR, URL
from app.collectors.moel.storage import upload_original
from app.db.moel.press import save_moel_document
from app.db.moel.source import EMBEDDING_DIMENSIONS, EMBEDDING_MODELS, get_connection, validate_attachment
from app.documents.chunkers.press import chunk_document
from app.paths import PROJECT_ROOT
from app.storage.originals import cleanup_committed_originals
from scripts.moel.press.body import restore_from_attachments


ROOT = PROJECT_ROOT
DATA_DIR = ROOT / "data/moel/press"
FEED = {
    "code": "MOEL_PRESS", "organization": "MOEL", "name": "고용노동부 보도자료",
    "dataset_type": "MOEL", "list_url": URL,
}


class PendingDocument(Exception):
    """앞 단계의 산출물이 없어 다음 실행에서 다시 확인할 게시물"""


def read_json(path):
    if not path.is_file():
        raise PendingDocument(f"파일 대기: {path}")

    return json.loads(path.read_text(encoding="utf-8"))


def attachment_source(article, attachment):
    document_id = article["external_id"]
    file_id = attachment["external_file_key"]

    if not isinstance(file_id, str) or not file_id.isdigit():
        raise ValueError("첨부파일 ID가 올바르지 않습니다.")

    ext = Path(attachment["original_filename"]).suffix.lower()
    source = DATA_DIR.resolve() / "attachments" / document_id / f"{file_id}{ext}"

    state_path = DATA_DIR / "collection/state.json"
    allow_restore = True

    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        entry = state.get(document_id, {})
        saved = [f for f in entry.get("files", [])
                 if f.get("external_file_key") == file_id and f.get("status") == "completed"]
        allow_restore = bool(saved) or not entry

        if len(saved) > 1:
            raise ValueError("수집 상태에 첨부파일 경로가 중복됐습니다.")

        if saved:
            source = ROOT.resolve() / saved[0]["path"]
            allowed = (".hwp", ".hwpx") if ext in (".hwp", ".hwpx") else (ext,)

            if (source.parent != (DATA_DIR / "attachments" / document_id).resolve()
                    or source.stem != file_id or source.suffix.lower() not in allowed):
                raise ValueError("수집 상태의 첨부파일 경로가 올바르지 않습니다.")

    if source.resolve() != source:
        raise ValueError("첨부파일 경로에 심볼릭 링크가 포함되어 있습니다.")

    return restore_attachment(source, "press", document_id, file_id) if allow_restore else source


def prepare_attachment(article, attachment):
    item = dict(attachment)
    ext = Path(item["original_filename"]).suffix.lower()
    source = attachment_source(article, attachment)
    document_id, file_id = article["external_id"], attachment["external_file_key"]

    if source.is_file():
        item.update(local_path=source.resolve(),
                    sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                    mime_type=mimetypes.guess_type(source.name)[0])

    # HWP/HWPX는 원본 메타데이터만 등록하고 DB에서 skipped로 처리
    if ext != ".pdf":
        return item

    if not source.is_file():
        raise PendingDocument(f"PDF 대기: {source}")

    if not is_valid_file(source):
        raise ValueError(f"원본 PDF 검증 실패: {source}")

    structured = read_json(DATA_DIR / "structured" / document_id / f"{file_id}.json")
    chunked = read_json(DATA_DIR / "chunks" / document_id / f"{file_id}.json")
    embedded = read_json(DATA_DIR / "embeddings" / document_id / f"{file_id}.json")

    for document in (structured, chunked):
        if (str(document.get("external_id")) != document_id
                or str(document.get("attachment_file_id")) != file_id):
            raise ValueError("구조화·청크 JSON의 게시물 또는 첨부파일 ID가 다릅니다.")

        if Path(document.get("source_file") or "").resolve() != source.resolve():
            raise ValueError("JSON의 원본 PDF 경로가 현재 첨부파일과 다릅니다.")

        if document.get("source_sha256") not in (None, item["sha256"]):
            raise ValueError("JSON의 원본 PDF 해시가 현재 첨부파일과 다릅니다.")

    if embedded.get("model") not in EMBEDDING_MODELS:
        raise ValueError("지원하지 않는 임베딩 모델입니다.")

    if embedded.get("dimensions") != EMBEDDING_DIMENSIONS:
        raise ValueError(f"임베딩은 {EMBEDDING_DIMENSIONS}차원이어야 합니다.")

    chunks = chunked["chunks"]
    vectors = embedded["embeddings"]

    if chunked.get("chunk_count") != len(chunks) or embedded.get("chunk_count") != len(vectors):
        raise ValueError("JSON의 청크 개수가 실제 목록과 다릅니다.")

    by_id = {v["chunk_id"]: v for v in vectors}

    if len(by_id) != len(vectors) or set(by_id) != {c["chunk_id"] for c in chunks}:
        raise ValueError("청크와 임베딩의 ID가 중복되거나 서로 다릅니다.")

    # 현재 원문·구조화 결과로 만든 청크와 대조하되 메타데이터만 바뀐 해시는 허용
    expected = chunk_document(structured, article)["chunks"]
    fields = ("chunk_id", "chunk_index", "text", "page_start", "page_end", "chunk_version")

    if [[c.get(k) for k in fields] for c in chunks] != [[c.get(k) for k in fields] for c in expected]:
        raise ValueError("청크가 현재 원문·구조화 결과와 다릅니다. 청킹을 다시 실행하세요.")

    combined = []

    for chunk in chunks:
        vector = by_id[chunk["chunk_id"]]

        if chunk["text"] != vector["text"]:
            raise ValueError("청크와 임베딩의 텍스트가 다릅니다.")

        if (chunk.get("chunk_version") != chunked.get("chunk_version")
                or chunk.get("input_hash") != chunked.get("input_hash")):
            raise ValueError("청크 JSON의 버전 또는 해시가 일치하지 않습니다.")

        combined.append({**chunk, "embedding": vector["embedding"]})

    item.update(chunks=combined, embedding_model=embedded["model"], mime_type="application/pdf",
                extraction_version=structured.get("extraction_version", "v1"))
    validate_attachment(item)

    return item


def load_article(path, connection=None):
    raw = read_json(path)
    document_id = raw["external_id"]

    if not isinstance(document_id, str) or not document_id.isdigit():
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    body = body_from_snapshot(
        path.with_suffix(".html"), BODY_SELECTOR, raw.get("body_text"), legacy_separator=" ",
    )

    # 모든 PDF를 검증한 뒤 게시물 단위로 저장하여 일부 첨부만 적재되는 것을 방지
    attachments = [prepare_attachment(raw, a) for a in raw["attachments"]]
    body = restore_from_attachments(body, attachments)
    originals = []

    # 검증된 원본만 업로드 DB 실패 후 재실행하면 같은 S3 객체를 재사용
    for attachment in attachments:
        source = attachment.pop("local_path", None)

        if source is not None:
            attachment["storage_key"] = upload_original(
                source, document_id, attachment["external_file_key"], attachment["sha256"],
            )
            originals.append((source, attachment["storage_key"], attachment["sha256"]))

    article = {**raw, "body_text": body, "raw_payload": raw, "payload_hash": hashlib.sha256(path.read_bytes()).hexdigest(),
               "preview": (body or "")[:200]}

    if connection is None:
        with get_connection() as active:
            result = save_moel_document(FEED, article, attachments, connection=active)
            cleanup_committed_originals(active, originals, replace=True)
        return result

    result = save_moel_document(FEED, article, attachments, connection=connection)
    cleanup_committed_originals(connection, originals, replace=True)

    return result


def article_paths(article_id=None):
    state_path = DATA_DIR / "collection/state.json"
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}

    if article_id is not None and not str(article_id).isdigit():
        raise ValueError("게시물 ID가 올바르지 않습니다.")

    ids = {str(article_id)} if article_id is not None else (
        {p.stem for p in (DATA_DIR / "raw").glob("*.json") if p.stem.isdigit()}
        | {key for key in state if key.isdigit()}
    )

    for document_id in sorted(ids, key=int):
        # 수정본이 있으면 수집 상태에 기록된 최신 원문 사용
        saved = state.get(document_id, {}).get("raw_json")
        path = ROOT / saved if saved else DATA_DIR / "raw" / f"{document_id}.json"
        path.resolve().relative_to((DATA_DIR / "raw").resolve())
        yield document_id, path


def run_load(article_id=None, connection=None):
    result = {"completed": 0, "pending": 0, "failed": 0, "documents": []}

    for document_id, path in article_paths(article_id):
        try:
            if read_json(path).get("external_id") != document_id:
                raise ValueError("원문 JSON의 게시물 ID가 파일 경로와 다릅니다.")

            record = load_article(path, connection=connection)
            result["completed"] += 1
            result["documents"].append({"external_id": document_id, "status": "completed", **record})
            print(f"[완료] {document_id} | 청크 {record['chunk_count']}개")
        except PendingDocument as error:
            result["pending"] += 1
            result["documents"].append({"external_id": document_id, "status": "pending", "error": str(error)})
            print(f"[대기] {document_id}: {error}")
        except Exception as error:
            result["failed"] += 1
            # DB 예외 메시지에는 연결 정보가 포함될 수 있어 출력하지 않음
            message = str(error) if isinstance(error, (ValueError, KeyError)) else type(error).__name__
            result["documents"].append({"external_id": document_id, "status": "failed", "error": message})
            print(f"[실패] {document_id}: {message}")

    print(f"\n적재 완료: {result['completed']}건 | 대기: {result['pending']}건 | 실패: {result['failed']}건")

    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article_id", nargs="?", help="생략하면 수집된 전체 게시물을 확인")

    args = parser.parse_args(argv)

    result = run_load(args.article_id)

    return 1 if result["failed"] or result["pending"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
