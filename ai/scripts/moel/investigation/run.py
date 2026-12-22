"""재해조사보고서 단계별 처리와 신규분 자동 적재."""
import argparse
import hashlib
import json
from contextlib import ExitStack
from pathlib import Path

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from openai import OpenAIError
from pymupdf import FileDataError

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import (
    DEFAULT_ROOT, collect, collected_incremental_ids, local_path, read_post,
)
from app.collectors.moel.state import load_state, locked, write_json
from app.documents.chunkers.investigation import VERSION as CHUNK_VERSION
from app.documents.pdf.moel.investigation import VERSION as STRUCTURE_VERSION
from scripts.moel.embed_chunks import DIMENSIONS, MODEL
from scripts.moel.investigation import chunk, embed, load, structure

from app.logging_config import run_moel_source


PIPELINE_STAGES = ("structure", "chunk", "embed", "load", "completed")
PROCESSOR_VERSION = f"{STRUCTURE_VERSION}/{CHUNK_VERSION}/{MODEL}/{DIMENSIONS}"


def _report_failure(result, stage, post_id, error, *, file_id=None):
    message = str(error) if isinstance(error, (CollectionError, ValueError)) else type(error).__name__
    result["failed"] += 1
    result["errors"].append({
        "stage": stage,
        "post_id": post_id,
        "file_id": file_id,
        "error": message,
    })


def process(root, stage, post_ids=(), *, failed_pages=(), restore_missing=True):
    result = {
        "processed": 0,
        "needs_review": 0,
        "failed": 0,
        "chunk_count": 0,
        "documents": [],
        "errors": [],
    }

    with locked(local_path(root, "collection", "investigation.json")):
        directory = local_path(root, "raw")
        selected = list(dict.fromkeys(post_ids))

        if not selected and stage != "run":
            selected = sorted(path.stem for path in directory.glob("*.json"))

        # 목록 조회가 실패해도 해당 페이지에서 보관한 원본은 재사용한다.
        if failed_pages:
            for path in sorted(directory.glob("*.json")):
                if path.stem in selected:
                    continue

                try:
                    post = read_post(root, path.stem)
                except (CollectionError, OSError, ValueError):
                    continue

                if post.get("list_url") in failed_pages:
                    selected.append(path.stem)

        if not selected:
            raise ValueError("수집 기록이 없습니다.")

        for post_id in selected:
            try:
                post = read_post(root, post_id)
            except (CollectionError, OSError, ValueError) as error:
                _report_failure(result, "manifest", post_id, error)
                continue

            metadata = {key: value for key, value in post.items() if key != "attachments"}

            for attachment in post["attachments"]:
                file_id = attachment["file_id"]
                current_stage = "structure" if stage in {"run", "structure"} else "chunk"

                try:
                    if current_stage == "structure":
                        structured = structure.process_attachment(root, metadata, attachment, restore_missing=restore_missing)
                    else:
                        structured = chunk.read_structured(root, metadata, attachment, restore_missing=restore_missing)

                    chunk_count = 0

                    if stage in {"run", "chunk"}:
                        current_stage = "chunk"
                        output = chunk.process_document(root, structured)
                        chunk_count = len(output["chunks"])
                except (CollectionError, FileDataError, OSError, ValueError, KeyError, TypeError) as error:
                    _report_failure(result, current_stage, post_id, error, file_id=file_id)
                    continue

                warnings = structured["warnings"]
                result["processed"] += 1
                result["needs_review"] += bool(warnings)
                result["chunk_count"] += chunk_count
                result["documents"].append({
                    "post_id": post_id,
                    "file_id": file_id,
                    "chunk_count": chunk_count,
                    "warnings": warnings,
                })

    return result


def run_pipeline(root=DEFAULT_ROOT, *, baseline_size=100, max_pages=1000, connection=None,
                 archive_originals=True):
    if baseline_size < 1 or max_pages < 1:
        raise ValueError("최초 수집 건수와 최대 페이지는 1 이상이어야 합니다.")

    root = Path(root).resolve()
    state_path = local_path(root, "pipeline", "state.json")
    source_lock = local_path(root, "collection", "investigation.json")
    result = {"collection": None, "completed": 0, "skipped": 0, "failed": 0,
              "documents": [], "errors": []}

    with locked(state_path), ExitStack() as db:
        state = load_state(state_path)

        if any(not isinstance(entry, dict) or entry.get("stage") not in PIPELINE_STAGES
               or not isinstance(entry.get("source_hash"), str) for entry in state.values()):
            raise ValueError("재해조사보고서 처리 상태가 올바르지 않습니다.")

        try:
            result["collection"] = collect(root, baseline_size=baseline_size, max_pages=max_pages)
            result["failed"] += result["collection"]["failed"]
        except (CollectionError, OSError, ValueError) as error:
            _report_failure(result, "collect", None, error)

        checked_connection = None

        for post_id in collected_incremental_ids(root):
            stage = "manifest"
            try:
                with locked(source_lock):
                    post = read_post(root, post_id)
                payload = json.dumps(post, ensure_ascii=False, sort_keys=True).encode("utf-8")
                source_hash = hashlib.sha256(payload).hexdigest()
                entry = state.get(post_id, {})
                same_source = entry.get("source_hash") == source_hash

                if same_source and entry["stage"] == "completed":
                    result["skipped"] += 1
                    continue

                start = "structure"

                if same_source and entry.get("processor_version") == PROCESSOR_VERSION:
                    start = entry["stage"]

                remaining = PIPELINE_STAGES[PIPELINE_STAGES.index(start):]

                for stage, next_stage in zip(remaining, remaining[1:]):
                    if stage in {"structure", "chunk", "embed"}:
                        if stage == "embed":
                            output = embed.run_embed(root, post_id, restore_missing=archive_originals)
                        else:
                            output = process(root, stage, [post_id], restore_missing=archive_originals)

                        if output["failed"]:
                            for error in output["errors"]:
                                result["errors"].append({**error, "stage": stage})

                            result["failed"] += output["failed"]
                            break
                    else:
                        if connection is None or connection.closed:
                            connection = db.enter_context(load.get_connection())

                        if checked_connection is not connection:
                            load.check_investigation_database(connection)
                            checked_connection = connection

                        with locked(source_lock):
                            saved = load.load_post(root, post_id, connection, archive_originals=archive_originals)

                    state[post_id] = {
                        "source_hash": source_hash,
                        "processor_version": PROCESSOR_VERSION,
                        "stage": next_stage,
                    }
                    write_json(state_path, state)
                else:
                    result["completed"] += 1
                    result["documents"].append({"post_id": post_id, **saved})
            except (CollectionError, OSError, ValueError, TypeError, KeyError,
                    OpenAIError, psycopg.Error, BotoCoreError, ClientError) as error:
                _report_failure(result, stage, post_id, error)

    return result


def main(stage=None):
    parser = argparse.ArgumentParser(description=__doc__)

    if stage is None:
        parser.add_argument("stage", choices=("collect", "structure", "chunk", "run", "pipeline"))

    parser.add_argument("--data-dir", "--root", dest="root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--page", action="append", type=int, help="수집할 목록 페이지")
    parser.add_argument("--post-id", action="append", help="처리할 게시물 ID. 여러 번 지정 가능")
    parser.add_argument("--baseline-size", type=int, default=100, help="증분 모드의 최초 수집 건수")
    parser.add_argument("--max-pages", type=int, default=1000, help="자동 목록 조회 한도")
    parser.add_argument("--without-s3", action="store_true", help="pipeline에서 원본 URL과 SHA-256으로 적재")
    args = parser.parse_args()
    stage = stage or args.stage

    if args.post_id and any(not key.isascii() or not key.isdigit() for key in args.post_id):
        parser.error("--post-id는 숫자만 지정하세요.")

    if args.page and stage in {"structure", "chunk"}:
        parser.error("--page는 collect 또는 run 단계에서 사용하세요.")

    if stage == "pipeline" and (args.page or args.post_id):
        parser.error("pipeline은 증분 수집만 실행하므로 --page나 --post-id를 받지 않습니다.")

    root = args.root.resolve()

    if stage == "pipeline":
        return run_moel_source(
            "investigation",
            lambda: run_pipeline(root, baseline_size=args.baseline_size, max_pages=args.max_pages,
                                 archive_originals=not args.without_s3),
            logger_name=__name__,
            detail_types=(),
            result_error_types=(CollectionError, OSError, ValueError),
            print_local_output=lambda result: print(json.dumps(result, ensure_ascii=False, indent=2)),
            exit_code_for=lambda result: int(result["failed"] > 0),
        )

    result = {"collection": None, "processing": None, "failed": 0}

    try:
        post_ids = args.post_id or []
        failed_pages = ()

        if stage in {"collect", "run"}:
            pages = args.page

            if stage == "run" and not pages and not post_ids:
                pages = [1]

            collection = collect(
                root,
                pages=pages,
                post_ids=post_ids,
                baseline_size=args.baseline_size,
                max_pages=args.max_pages,
            )
            result["collection"] = collection
            result["failed"] += collection["failed"]
            post_ids = collection["post_ids"]

            if not args.post_id:
                failed_pages = collection["failed_pages"]

        if stage != "collect":
            processing = process(root, stage, post_ids, failed_pages=failed_pages, restore_missing=not args.without_s3)
            result["processing"] = processing
            result["failed"] += processing["failed"]
    except (CollectionError, OSError, ValueError) as error:
        result["error"] = str(error)
        result["failed"] += 1

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["failed"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
