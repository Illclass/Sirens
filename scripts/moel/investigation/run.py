"""재해조사보고서 수집·구조화·청킹을 로컬에서 실행한다."""

import argparse
import json
from pathlib import Path
import sys

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import DEFAULT_ROOT, collect, original_path, pdf_sha256
from app.collectors.moel.state import locked, write_json
from app.documents.chunkers.investigation import chunk_document
from app.documents.pdf.moel.investigation import VERSION as STRUCTURE_VERSION, structure_pdf


def process(root, stage, posts):
    with locked(root / "collection" / "investigation.json"):
        for post in posts:
            post_id = post["post_id"]
            metadata = {key: value for key, value in post.items() if key != "attachments"}
            for item in post["attachments"]:
                file_id = item["file_id"]
                source = original_path(root, post_id, file_id)
                if pdf_sha256(source) != item["sha256"]:
                    raise ValueError(f"첨부 SHA-256 불일치: {post_id}/{file_id}")
                target = root / "structured" / post_id / f"{file_id}.json"
                if stage in {"run", "structure"}:
                    structured = {**structure_pdf(source, metadata), "post": metadata, "attachment": item}
                    write_json(target, structured)
                else:
                    structured = json.loads(target.read_text(encoding="utf-8"))
                    if (structured.get("version") != STRUCTURE_VERSION or structured.get("post") != metadata
                            or structured.get("attachment") != item):
                        raise ValueError(f"현재 수집본을 다시 구조화하세요: {post_id}/{file_id}")
                if stage in {"run", "chunk"}:
                    output = chunk_document(structured)
                    write_json(root / "chunks" / post_id / f"{file_id}.json", output)
                    print(f"{post_id}/{file_id} 청크 {len(output['chunks'])}개", flush=True)
                if structured["warnings"]:
                    print(f"{post_id}/{file_id} 검토: {', '.join(structured['warnings'])}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("collect", "structure", "chunk", "run"))
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--page", action="append", type=int, help="수집할 목록 페이지. 여러 번 지정 가능")
    parser.add_argument("--post-id", action="append", help="처리할 게시물 ID. 여러 번 지정 가능")
    args = parser.parse_args()
    if args.post_id and any(not key.isascii() or not key.isdigit() for key in args.post_id):
        parser.error("--post-id는 숫자만 지정하세요.")
    if args.page and args.stage in {"structure", "chunk"}:
        parser.error("--page는 collect 또는 run 단계에서 사용하세요.")
    root = args.root.resolve()

    try:
        if args.stage in {"collect", "run"}:
            posts = collect(root, pages=args.page or [1], post_ids=args.post_id or [])
            print(f"수집 {len(posts)}건", flush=True)
        else:
            directory = root / "raw"
            paths = ([directory / f"{key}.json" for key in dict.fromkeys(args.post_id)]
                     if args.post_id else sorted(directory.glob("*.json")))
            if not paths:
                raise ValueError("수집 기록이 없습니다.")
            posts = [json.loads(path.read_text(encoding="utf-8")) for path in paths]
        if args.stage != "collect":
            process(root, args.stage, posts)
    except (CollectionError, OSError, ValueError) as error:
        print(f"재해조사보고서 작업 실패: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
