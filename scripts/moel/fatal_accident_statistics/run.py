"""중대재해 알림e 통계를 수집하고 선택적으로 PostgreSQL에 적재한다."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
import sys

import psycopg
import requests
from botocore.exceptions import BotoCoreError, ClientError

from app.collectors.moel.fatal_accident_statistics import TABLES, Period, collect
from app.db.moel.fatal_accident_statistics import get_connection, load
from app.storage.originals import store_original_bytes
from app.storage.s3_client import S3BucketSettings, create_s3_client


def archive_responses(collection, *, settings=None, client=None):
    responses = dict(collection.responses)

    if set(responses) != set(TABLES) or len(responses) != len(collection.responses):
        raise ValueError("통계 원본 응답이 모두 필요합니다.")

    period = collection.period
    settings = settings or S3BucketSettings.from_environment()
    client = client if client is not None else create_s3_client(settings)
    prefix = f"moel/statistics/originals/{period.kind}/{period.start}/{period.end}"
    keys = {}

    for group, raw in responses.items():
        digest = sha256(raw).hexdigest()
        keys[group] = store_original_bytes(
            f"{prefix}/{group}/{digest}.json", raw, digest, "application/json", settings=settings, client=client,
        )

    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("provisional", "final"))
    parser.add_argument("year", type=int)
    parser.add_argument("--quarter", type=int, choices=(1, 2, 3, 4))
    parser.add_argument("--load", action="store_true", help="DATABASE_URL의 통계 테이블에 적재")
    parser.add_argument("--without-s3", action="store_true", help="--load 시 원본 응답 보관 생략")
    args = parser.parse_args()
    try:
        period = Period(args.kind, args.year, args.quarter)
    except ValueError as error:
        parser.error(str(error))

    try:
        collection = collect(period)
        storage_keys = {}

        if args.load:
            if not args.without_s3:
                storage_keys = archive_responses(collection)

            with get_connection() as connection:
                count = load(connection, collection)
            print(f"통계 {count}행 적재", file=sys.stderr)
    except psycopg.errors.UndefinedTable:
        print("통계 테이블이 없습니다. app/db/moel/fatal_accident_statistics.sql을 먼저 적용하세요.", file=sys.stderr)
        return 1
    except psycopg.Error as error:
        print(f"통계 DB 적재 실패 ({type(error).__name__})", file=sys.stderr)
        return 1
    except requests.RequestException as error:
        print(f"알림e 통계 요청 실패 ({type(error).__name__})", file=sys.stderr)
        return 1
    except (BotoCoreError, ClientError) as error:
        print(f"통계 원본 S3 보관 실패 ({type(error).__name__})", file=sys.stderr)
        return 1
    except ValueError as error:
        print(str(error), file=sys.stderr)
        return 1

    payload = {
        "statistics_kind": period.kind,
        "period_start": period.start.isoformat(),
        "period_end": period.end.isoformat(),
        "source_url": period.source_url,
        "collected_at": collection.collected_at.isoformat(),
        "rows": [asdict(row) for row in collection.rows],
    }

    if storage_keys:
        payload["storage_keys"] = storage_keys

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
