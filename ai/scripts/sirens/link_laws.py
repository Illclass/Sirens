"""수집이나 OCR을 실행하지 않고 사이렌과 근거 조문을 연결합니다.

    python -B -m scripts.sirens.link_laws                       # 대기 중인 연결 처리
    python -B -m scripts.sirens.link_laws --backfill            # 연결이 모자란 기존 사이렌까지 처리
    python -B -m scripts.sirens.link_laws --relink --limit 20   # 기존 사이렌 20건을 다시 연결해 보고 되돌림(DB 변경 없음)
    python -B -m scripts.sirens.link_laws --relink --apply      # 기존 사이렌 전부를 현재 방식으로 다시 연결

--relink는 원문 인용 → 사고 내용에 적용되는 의무 조문 → 작업 규칙 조문 순서로 최대 3개를 다시 고릅니다.
원문 인용 조문은 지우지 않습니다. OPENAI_API_KEY와 DATABASE_URL이 필요합니다.
"""

import argparse
import json
import os

import psycopg
from dotenv import load_dotenv
from openai import OpenAIError

from app.agents.llm import DEFAULT_MODEL, make_client
from app.db.sirens.law_links import applicable_picker, process_pending_law_links, relink_law_links
from app.paths import ENV_FILE


def relink(apply, limit):
    load_dotenv(ENV_FILE)

    if not os.getenv("OPENAI_API_KEY"):
        raise ValueError("OPENAI_API_KEY가 설정되지 않았습니다.")

    with make_client(DEFAULT_MODEL) as client, \
            psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=5, autocommit=True) as connection:
        return relink_law_links(connection, pick=applicable_picker(client), apply=apply, limit=limit)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--backfill", action="store_true",
                        help="기존 사이렌의 누락된 연결을 대기열에 넣고 처리 가능한 건을 모두 처리합니다.")
    parser.add_argument("--relink", action="store_true", help="기존 사이렌의 조문 연결을 현재 방식으로 다시 만듭니다.")
    parser.add_argument("--apply", action="store_true", help="--relink 결과를 DB에 반영합니다(없으면 해 보고 되돌림).")
    parser.add_argument("--limit", type=int, help="--relink할 사이렌 수(확인 실행 기본 20, 반영 기본 전부)")
    args = parser.parse_args(argv)

    if args.apply and not args.relink:
        parser.error("--apply는 --relink와 함께 사용하세요.")

    if args.limit is not None and args.limit < 1:
        parser.error("--limit은 1 이상이어야 합니다.")

    try:
        if args.relink:
            summary = relink(args.apply, args.limit if args.limit or args.apply else 20)
        else:
            summary = process_pending_law_links(backfill=args.backfill)
    except (psycopg.Error, ValueError, KeyError, OpenAIError) as error:
        summary = {"status": "failed", "error": type(error).__name__}

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return int(summary["status"] != "success")


if __name__ == "__main__":
    raise SystemExit(main())
