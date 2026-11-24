"""사이렌 수집 기록·로컬 원본의 문서·첨부 근거 탐색"""
import hashlib
import json
import mimetypes
import unicodedata
from pathlib import Path

from app.paths import DATA_DIR
from app.collectors.kosha.existing import attachment_key


def read_json(path: Path, default):
    if not path.exists():
        return default

    return json.loads(path.read_text(encoding="utf-8"))


def normalized(value: str) -> str:
    return unicodedata.normalize("NFC", value)


class EvidenceIndex:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.directory = data_dir / "sirens"
        self.state = read_json(self.directory / "collection/state.json", {})
        self.records = {
            row["source_image_url"]: row
            for row in self.state.get("images", {}).values()
            if row.get("source_image_url")
        }
        self.paths = {
            normalized(path.stem): path
            for path in (self.directory / "downloaded_cards").glob("*")
            if path.is_file() and not path.is_symlink()
        }

    def resolve(self, accident: dict) -> dict:
        source = accident.get("source_image_url")
        collected = {
            **accident.get("collection", {}),
            **self.records.get(source, {}),
        }
        path = self.paths.get(normalized(accident.get("title") or ""))
        filename = collected.get("source_filename") or (path.name if path else None)

        # 과거 게시물 번호가 없는 경우에는 실제 첨부·기존 UUID를 근거로 연결
        file_key = attachment_key(source) or f"legacy:{accident['id']}"
        post_ids = collected.get("post_ids") or []
        images = self.state.get("images", {})
        documents = []

        for post_id in sorted(set(str(value) for value in post_ids)):
            post = self.state.get("posts", {}).get(post_id, {})
            expected_files = []

            for key in post.get("attachment_ids", [file_key]):
                attachment = images.get(key, {})

                if attachment.get("status") == "ignored" and attachment.get("reason") == "non_image_attachment":
                    continue

                expected_files.append(key)

            documents.append({
                "external_id": f"post:{post_id}",
                "post_id": post_id,
                "title": post.get("title") or collected.get("board_title"),
                "raw_payload": post.get("source_post"),
                "expected_files": expected_files,
                "lookup_complete": post.get("lookup_complete") is True,
            })

        if not documents:
            documents.append({
                "external_id": f"attachment:{file_key}",
                "post_id": None,
                "title": accident.get("title"),
                "raw_payload": None,
                "expected_files": [file_key],
                "lookup_complete": True,
            })

        raw = {}

        if filename:
            for folder in ("raw_local", "raw"):
                raw = read_json(self.directory / folder / f"{Path(filename).stem}.json", {})

                if raw:
                    break

        # 영역 정리에서 제외된 각주도 원시 OCR에 있으면 근거 텍스트에 보존
        texts = [
            field.get("inferText", "").strip()
            for image in raw.get("images", [])
            for field in image.get("fields", [])
            if field.get("inferText", "").strip()
        ]

        digest = collected.get("sha256")

        if path:
            checksum = hashlib.sha256()

            with path.open("rb") as image:
                for chunk in iter(lambda: image.read(1024 * 1024), b""):
                    checksum.update(chunk)

            digest = checksum.hexdigest()

        return {
            "documents": documents,
            "file_key": file_key,
            "filename": filename,
            "source_url": source or f"urn:sirens:{accident['id']}",
            "source_url_missing": not bool(source),
            "sha256": digest,
            "mime_type": mimetypes.guess_type(filename or "")[0],
            "extracted_text": "\n".join(texts) or accident.get("description"),
            "ocr_engine": raw.get("engine") or ("legacy-clova" if raw else None),
            "warnings": raw.get("prepared", {}).get("warnings", []),
        }
