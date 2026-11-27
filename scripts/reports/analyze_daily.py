"""일일 근거 JSON의 사고·법령 개정 항목마다 조사 에이전트를 실행해 분석 JSON을 만듭니다.

결과 파일은 generate_daily --analyses로 리포트에 붙입니다. DB는 읽기 전용 세션으로 읽고, 기존 파일은 덮어쓰지 않습니다.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.agents.daily import run_daily_analyses
from app.agents.llm import DEFAULT_MODEL
from app.paths import ENV_FILE


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="collect_evidence가 만든 일일 근거 JSON")
    parser.add_argument("--output", type=Path, required=True, help="새 분석 JSON 경로(기존 파일은 덮어쓰지 않음)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--workers", type=int, default=3, help="동시에 실행할 에이전트 수")
    parser.add_argument("--limit", type=int, help="분석할 최대 항목 수")
    args = parser.parse_args(argv)

    # 모델 호출이 끝난 뒤 저장에서 실패하지 않도록 실행 전에 경로를 확인합니다.
    if args.output.exists() or args.output.is_symlink():
        parser.error(f"이미 있는 파일입니다: {args.output}")

    if not args.output.parent.is_dir():
        parser.error(f"저장할 폴더가 없습니다: {args.output.parent}")

    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--workers와 --limit은 1 이상이어야 합니다.")

    load_dotenv(ENV_FILE)
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        parser.error("DATABASE_URL이 설정되지 않았습니다.")

    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"근거 JSON 읽기 실패: {error}", file=sys.stderr)
        return 1

    result = run_daily_analyses(payload, database_url=database_url, model=args.model, workers=args.workers,
                                limit=args.limit)

    try:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n")
    except OSError as error:
        print(f"분석 JSON 저장 실패 ({error.strerror})", file=sys.stderr)
        return 1

    for key, error in result["errors"].items():
        print(f"경고: {key} 분석 실패 ({error})", file=sys.stderr)

    print(f"{args.output} · 대상 {len(result['targets'])}건 · 완료 {len(result['analyses'])}건 · 실패 {len(result['errors'])}건")
    return 1 if result["targets"] and not result["analyses"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
