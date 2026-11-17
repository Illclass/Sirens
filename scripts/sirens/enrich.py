"""기존 JSON·DB의 빈 지역·기인물만 본문 근거로 채웁니다."""
import argparse
import copy
import gzip
import json
import os
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
from dotenv import load_dotenv
from openai import OpenAI

from app.paths import DATA_DIR, ENV_FILE, PROJECT_ROOT
from app.ocr.facts import (
    extract_facts_batch, facts_key, is_blank, validated_facts,
)
from app.ocr.pipeline import save_json
from app.db.schema import MIGRATION_LOCK, require_schema_ready
from scripts.sirens.migrate import snapshot, table_counts
from scripts.sirens.run import pipeline_lock


FIELDS = {"지역": "region", "기인물": "cause_object"}


def fill_blanks(record, values, *, database=False):
    result = copy.deepcopy(record)
    for name, column in FIELDS.items():
        key = column if database else name
        if is_blank(result.get(key)) and values.get(name):
            result[key] = values[name]
    return result


def verify_record(before, after, *, database=False):
    allowed = set(FIELDS.values() if database else FIELDS)
    if set(before) - set(after):
        raise ValueError("기존 필드가 삭제됐습니다.")
    for key, value in after.items():
        if before.get(key) == value:
            continue
        if key not in allowed or not is_blank(before.get(key)):
            raise ValueError(f"빈 지역·기인물 이외의 값이 변경됐습니다: {key}")
        description = before.get("description" if database else "내용") or ""
        if not isinstance(value, str) or value not in description:
            raise ValueError("추출값이 원래 사고 내용에 없습니다.")


def fill_database(connection, record, values):
    region, cause = values.get("지역"), values.get("기인물")
    return connection.execute(
        """
        UPDATE public.sirens SET
            region = CASE
                WHEN NULLIF(btrim(region), '') IS NULL AND %s::text IS NOT NULL THEN %s
                ELSE region END,
            cause_object = CASE
                WHEN NULLIF(btrim(cause_object), '') IS NULL AND %s::text IS NOT NULL THEN %s
                ELSE cause_object END
        WHERE id = %s AND description IS NOT DISTINCT FROM %s
          AND ((NULLIF(btrim(region), '') IS NULL AND %s::text IS NOT NULL)
            OR (NULLIF(btrim(cause_object), '') IS NULL AND %s::text IS NOT NULL))
        """,
        (region, region, cause, cause, record["id"], record["description"], region, cause),
    ).rowcount


def load_sources():
    directory = DATA_DIR / "sirens"
    paths = [directory / "all_accidents.json", *sorted((directory / "structured").glob("*.json"))]
    originals = {path: path.read_bytes() for path in paths}
    documents = {path: json.loads(raw) for path, raw in originals.items()}
    with psycopg.connect(
        os.environ["DATABASE_URL"], connect_timeout=5,
        options="-c default_transaction_read_only=on",
    ) as connection:
        require_schema_ready(connection)
        database = snapshot(connection)
    return originals, documents, database


def make_jobs(documents, database):
    jobs = {}
    for record in database.values():
        text = record.get("description")
        if text and any(is_blank(record.get(column)) for column in FIELDS.values()):
            jobs[facts_key(text)] = text
    for value in documents.values():
        for record in value if isinstance(value, list) else [value]:
            text = record.get("내용")
            if text and any(is_blank(record.get(name)) for name in FIELDS):
                jobs[facts_key(text)] = text
    return jobs


def prepare_cache(jobs, *, batch_size, workers, limit=None, retry_missing=False):
    path = DATA_DIR / "sirens/collection/facts_cache.json"
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    pending = {}
    for key, text in jobs.items():
        item = cache.get(key)
        missing = item is not None and any(
            is_blank(value) for value in validated_facts(text, item["facts"]).values()
        )
        if item is None or (retry_missing and missing):
            pending[key] = text
    items = list(pending.items())
    if limit is not None:
        items = items[:limit]
    batches = [dict(items[index:index + batch_size]) for index in range(0, len(items), batch_size)]
    print(f"추출 대상 본문 {len(jobs)}개, 캐시 {len(jobs) - len(pending)}개, 이번 요청 {len(items)}개", flush=True)

    def extract(batch):
        with OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=120, max_retries=3) as client:
            try:
                return extract_facts_batch(batch, client, retry_missing=retry_missing)
            except ValueError:
                # 배치 식별자가 어긋나면 내용을 섞지 않고 단건으로 다시 추출합니다.
                result = {}
                for key, text in batch.items():
                    result.update(extract_facts_batch({key: text}, client, retry_missing=retry_missing))
                return result

    # 완료된 배치부터 저장해 중단·재실행 때 같은 본문을 다시 요청하지 않습니다.
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(extract, batch) for batch in batches]
        failures = []
        for index, future in enumerate(as_completed(futures), start=1):
            try:
                results = future.result()
            except Exception as error:
                failures.append(type(error).__name__)
                print(f"추출 배치 실패: {type(error).__name__}. 완료 결과는 유지합니다.", flush=True)
                continue
            for key, result in results.items():
                old = cache.get(key)
                if retry_missing:
                    result["retried_missing"] = True
                    # 재검토는 확인된 추출값도 덮어쓰지 않고 빈 값만 보충합니다.
                    if old:
                        old_values = validated_facts(jobs[key], old["facts"])
                        for name, column in FIELDS.items():
                            if old_values[name]:
                                result["facts"][column] = old["facts"][column]
                        result["values"] = validated_facts(jobs[key], result["facts"])
                cache[key] = result
            save_json(path, cache)
            print(f"추출 배치 {index}/{len(batches)} 완료", flush=True)
        if failures:
            raise RuntimeError(f"추출 {len(failures)}개 배치가 실패했습니다. 캐시를 유지했으므로 재실행할 수 있습니다.")

    return cache


def plan_updates(documents, database, cache):
    def values(text):
        item = cache.get(facts_key(text or ""))
        return validated_facts(text or "", item["facts"]) if item else {}

    updated_documents = {}
    for path, value in documents.items():
        old_rows = value if isinstance(value, list) else [value]
        new_rows = []
        for record in old_rows:
            result = fill_blanks(record, values(record.get("내용")))
            verify_record(record, result)
            new_rows.append(result)
        updated_documents[path] = new_rows if isinstance(value, list) else new_rows[0]

    updated_database = {}
    for record_id, record in database.items():
        result = fill_blanks(record, values(record.get("description")), database=True)
        verify_record(record, result, database=True)
        updated_database[record_id] = result
    return updated_documents, updated_database


def summarize(documents, updated_documents, database, updated_database):
    old_rows = [row for value in documents.values() for row in (value if isinstance(value, list) else [value])]
    new_rows = [row for value in updated_documents.values() for row in (value if isinstance(value, list) else [value])]
    result = {"json_records": len(old_rows), "database_records": len(database)}
    for label, before, after, fields in (
        ("json", old_rows, new_rows, list(FIELDS)),
        ("database", list(database.values()), list(updated_database.values()), list(FIELDS.values())),
    ):
        result[label] = {
            field: {
                "filled": sum(is_blank(old.get(field)) and not is_blank(new.get(field))
                              for old, new in zip(before, after, strict=True)),
                "remaining_blank": sum(is_blank(row.get(field)) for row in after),
            }
            for field in fields
        }
    return result


def apply_updates(originals, documents, database, updated_documents, updated_database):
    stamp = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y%m%d_%H%M%S_%f")
    backup_root = PROJECT_ROOT / "archive/backups"
    json_backup = backup_root / "json" / f"facts_{stamp}"
    db_backup = backup_root / "db" / f"facts_{stamp}.json.gz"
    written = []

    try:
        with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5) as connection:
            with connection.transaction():
                connection.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
                connection.execute("LOCK TABLE public.sirens, public.document_chunks IN SHARE ROW EXCLUSIVE MODE")
                if snapshot(connection) != database:
                    raise ValueError("추출 중 DB가 바뀌었습니다. 최신 데이터로 다시 실행하세요.")
                counts = table_counts(connection)
                chunks = connection.execute("SELECT to_jsonb(c) FROM public.document_chunks c ORDER BY chunk_id").fetchall()
                for path, raw in originals.items():
                    if path.read_bytes() != raw:
                        raise ValueError("추출 중 JSON이 바뀌었습니다. 최신 데이터로 다시 실행하세요.")
                    target = json_backup / path.relative_to(DATA_DIR / "sirens")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, target)
                    if target.read_bytes() != raw:
                        raise ValueError("JSON 백업 검증에 실패했습니다.")
                db_backup.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(db_backup, "wt", encoding="utf-8") as stream:
                    json.dump({"sirens": database, "document_chunks": chunks, "counts": counts}, stream, ensure_ascii=False)
                with gzip.open(db_backup, "rt", encoding="utf-8") as stream:
                    if json.load(stream)["sirens"] != database:
                        raise ValueError("DB 백업 검증에 실패했습니다.")

                for record_id, record in database.items():
                    result = updated_database[record_id]
                    if result != record:
                        affected = fill_database(connection, record, {
                            name: result.get(column) for name, column in FIELDS.items()
                        })
                        if affected != 1:
                            raise ValueError("DB 업데이트 대상이 달라졌습니다.")
                if snapshot(connection) != updated_database or table_counts(connection) != counts:
                    raise ValueError("DB 기존 값 또는 행 수 보존 검증에 실패했습니다.")
                if connection.execute("SELECT to_jsonb(c) FROM public.document_chunks c ORDER BY chunk_id").fetchall() != chunks:
                    raise ValueError("검색 조각이나 벡터가 변경됐습니다.")
                for path, result in updated_documents.items():
                    if documents[path] != result:
                        save_json(path, result)
                        written.append(path)
                    if json.loads(path.read_text(encoding="utf-8")) != result:
                        raise ValueError("JSON 저장 검증에 실패했습니다.")
                # 커밋 실패도 아래 복구 범위 안에서 처리합니다.
                connection.execute("SET CONSTRAINTS ALL IMMEDIATE")
    except Exception:
        for path in written:
            shutil.copy2(json_backup / path.relative_to(DATA_DIR / "sirens"), path)
        raise

    return {"json_backup": str(json_backup), "database_backup": str(db_backup),
            "counts_preserved": counts, "embeddings_and_chunks_unchanged": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="백업 후 JSON·DB의 빈 두 필드만 변경")
    parser.add_argument("--extract-only", action="store_true", help="추출 캐시만 준비하고 원본·DB는 유지")
    parser.add_argument("--retry-missing", action="store_true", help="빈 추출 결과를 본문 근거로 한 번 더 검토")
    parser.add_argument("--limit", type=int, help="추출 전용 실행에서 처리할 본문 수")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 20 or not 1 <= args.workers <= 8:
        parser.error("배치 크기는 1~20, 동시 요청은 1~8이어야 합니다.")
    if args.apply and args.extract_only:
        parser.error("적용과 추출 전용은 별도 실행하세요.")
    if args.retry_missing and not (args.apply or args.extract_only):
        parser.error("--retry-missing은 적용 또는 추출 전용 실행과 함께 지정하세요.")
    if args.limit is not None and (not args.extract_only or args.limit < 1):
        parser.error("--limit은 추출 전용 실행에서 양수로 지정하세요.")

    load_dotenv(ENV_FILE)
    with pipeline_lock():
        originals, documents, database = load_sources()
        jobs = make_jobs(documents, database)
        if args.apply or args.extract_only:
            cache = prepare_cache(
                jobs, batch_size=args.batch_size, workers=args.workers,
                limit=args.limit, retry_missing=args.retry_missing,
            )
        else:
            cache_path = DATA_DIR / "sirens/collection/facts_cache.json"
            cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
        updated_documents, updated_database = plan_updates(documents, database, cache)
        result = summarize(documents, updated_documents, database, updated_database)
        result.update(applied=args.apply, descriptions=len(jobs), uncached=sum(key not in cache for key in jobs))
        if args.apply:
            if result["uncached"]:
                raise ValueError("추출이 끝나지 않은 본문이 있습니다.")
            changed = any(documents[path] != value for path, value in updated_documents.items()) or database != updated_database
            if changed:
                result.update(apply_updates(originals, documents, database, updated_documents, updated_database))
            result["inserted"] = 0
            result["embedding_calls"] = 0
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
