"""중대재해 알림e 통계를 수집하고 선택적으로 PostgreSQL에 적재한다."""

import argparse
from dataclasses import asdict
import json
import sys

import psycopg
import requests

from app.collectors.moel.fatal_accident_statistics import Period, collect
from app.db.moel.fatal_accident_statistics import get_connection, load


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("provisional", "final"))
    parser.add_argument("year", type=int)
    parser.add_argument("--quarter", type=int, choices=(1, 2, 3, 4))
    parser.add_argument("--load", action="store_true", help="DATABASE_URL의 통계 테이블에 적재")
    args = parser.parse_args()
    try:
        period = Period(args.kind, args.year, args.quarter)
    except ValueError as error:
        parser.error(str(error))

    try:
        collection = collect(period)

        if args.load:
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
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
