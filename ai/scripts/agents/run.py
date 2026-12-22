"""조사 에이전트를 한 건 실행하고 결과와 조사 기록을 JSON으로 저장합니다.

사용:
  .venv/bin/python -m scripts.agents.run incident --siren-id <사이렌 UUID> --output <새 JSON 경로>
  .venv/bin/python -m scripts.agents.run news --document-id <독립 사고 기사 문서 ID> --output <새 JSON 경로>
  .venv/bin/python -m scripts.agents.run law --document-id <문서 ID> --output <새 JSON 경로>
  .venv/bin/python -m scripts.agents.run press --document-id <보도자료 문서 ID> --output <새 JSON 경로>
  .venv/bin/python -m scripts.agents.run verdict --document-id <판결 기사 문서 ID> --output <새 JSON 경로>

DB 세션을 읽기 전용으로 열고, 기존 파일은 덮어쓰지 않습니다.
"""
import argparse
import json
import os
import sys
from pathlib import Path
from uuid import UUID

import psycopg
from dotenv import load_dotenv
from openai import OpenAIError

from app.agents.document_impact import analyze_press_release, analyze_verdict
from app.agents.incident import investigate_incident, investigate_news_incident
from app.agents.law_impact import analyze_law_change
from app.agents.llm import DEFAULT_MODEL, AgentModelError
from app.paths import ENV_FILE


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="agent", required=True)
    incident = commands.add_parser("incident", help="중대재해 사고 심층 조사")
    incident.add_argument("--siren-id", type=UUID, required=True)
    news = commands.add_parser("news", help="사이렌에 없는 독립 사고 기사 심층 조사")
    news.add_argument("--document-id", type=int, required=True)
    law = commands.add_parser("law", help="법령·고시 개정 영향 분석")
    law.add_argument("--document-id", type=int, required=True)
    press = commands.add_parser("press", help="고용노동부 보도자료 업무 영향 분석")
    press.add_argument("--document-id", type=int, required=True)
    verdict = commands.add_parser("verdict", help="판결 기사 업무 영향 분석")
    verdict.add_argument("--document-id", type=int, required=True)

    for command in (incident, news, law, press, verdict):
        command.add_argument("--output", type=Path, required=True, help="새 결과 JSON 경로(기존 파일은 덮어쓰지 않음)")
        command.add_argument("--model", default=DEFAULT_MODEL)

    args = parser.parse_args(argv)

    # 모델 호출이 끝난 뒤 저장에서 실패하면 비용과 시간이 버려지므로 실행 전에 경로를 확인합니다.
    if args.output.exists() or args.output.is_symlink():
        parser.error(f"이미 있는 파일입니다: {args.output}")

    if not args.output.parent.is_dir():
        parser.error(f"저장할 폴더가 없습니다: {args.output.parent}")

    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        parser.error("DATABASE_URL이 설정되지 않았습니다.")

    try:
        with psycopg.connect(database_url, connect_timeout=5, autocommit=True) as connection:
            # 에이전트는 DB를 읽기만 합니다. 세션 전체를 읽기 전용으로 둬 실수로도 쓰지 않게 합니다.
            connection.execute("SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY")
            # 벡터·본문 검색이 느려져도 한 조회가 실행 전체를 붙잡지 않게 합니다.
            connection.execute("SET statement_timeout = '30s'")

            if args.agent == "incident":
                result = investigate_incident(connection, str(args.siren_id), model=args.model)
            elif args.agent == "news":
                result = investigate_news_incident(connection, args.document_id, model=args.model)
            elif args.agent == "press":
                result = analyze_press_release(connection, args.document_id, model=args.model)
            elif args.agent == "verdict":
                result = analyze_verdict(connection, args.document_id, model=args.model)
            else:
                result = analyze_law_change(connection, args.document_id, model=args.model)
    except (psycopg.Error, OpenAIError, AgentModelError, ValueError) as error:
        print(f"에이전트 실행 실패 ({type(error).__name__}: {error})", file=sys.stderr)
        return 1

    try:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n")
    except OSError as error:
        print(f"결과 저장 실패 ({error.strerror})", file=sys.stderr)
        return 1

    calls = result["trace"]["calls"]
    print(f"{args.output} · 도구 호출 {len(calls)}회(실패 {sum(bool(call['error']) for call in calls)}) · "
          f"근거 {len(result['trace']['evidence'])}건 · 제외 항목 {len(result['dropped'])}건 · {result['stop_reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
