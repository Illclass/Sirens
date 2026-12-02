"""담당 분야별 맞춤 리포트에 쓸 근거를 읽기 전용으로 조회합니다."""
import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from app.paths import ENV_FILE
from app.reports.daily.evidence import collect_evidence, load_routing


def main(argv=None):
    config = load_routing()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", choices=config["domains"], action="append", required=True)
    parser.add_argument("--report-date", type=date.fromisoformat, help="일일 보고서 발행일(KST). 전날 공개 자료를 조회합니다.")
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--as-of", type=date.fromisoformat, help="마감일 확인 기준일. 기본값은 --end.")
    parser.add_argument("--output", type=Path, help="새 근거 JSON을 저장할 경로. 기본값은 표준 출력.")
    args = parser.parse_args(argv)

    if args.report_date:
        if args.start or args.end or args.as_of:
            parser.error("--report-date는 --start, --end, --as-of와 함께 사용할 수 없습니다.")

        start = end = args.report_date - timedelta(days=1)
        as_of = args.report_date
    else:
        start, end = args.start, args.end
        as_of = args.as_of or end

        if not start or not end or not start <= end <= as_of:
            parser.error("--start와 --end를 함께 지정하고 --start <= --end <= --as-of 순서를 확인하세요.")

    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        parser.error("DATABASE_URL이 설정되지 않았습니다.")

    try:
        with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection:
            evidence = collect_evidence(connection, config, args.domain, start, end, as_of, daily=bool(args.report_date))
    except psycopg.Error as error:
        print(f"DB 근거 조회 실패 ({type(error).__name__}, {error.sqlstate or 'connection'})", file=sys.stderr)
        return 1

    payload = json.dumps(evidence, indent=2, ensure_ascii=False, default=str) + "\n"

    if args.output:
        try:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(payload)
        except OSError as error:
            print(f"근거 JSON 저장 실패 ({error.strerror})", file=sys.stderr)
            return 1
    else:
        print(payload, end="")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
