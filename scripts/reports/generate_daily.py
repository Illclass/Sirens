"""저장된 근거 JSON으로 분야별 일일 리포트 HTML을 생성합니다."""
import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAIError
from pydantic import ValidationError

from app.paths import ENV_FILE
from app.reports.daily.analyses import add_impact_references, attach_analyses
from app.reports.daily.drafting import DEFAULT_MODEL, generate_daily_reports
from app.reports.render import SIREN_URL_ENV, check_siren_url_template, write_report_files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="일일 근거 JSON")
    parser.add_argument("--output-dir", type=Path, required=True, help="결과를 저장할 새 디렉터리")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="OpenAI 구조화 출력 모델")
    parser.add_argument("--no-impact", action="store_true", help="AI 업무 영향 판단(참조 분야 추가)을 하지 않습니다")
    parser.add_argument("--analyses", type=Path, help="analyze_daily가 만든 분석 JSON. 사고·법령 항목에 심층 분석을 붙입니다")
    args = parser.parse_args(argv)

    if args.output_dir.exists() or args.output_dir.is_symlink():
        parser.error("--output-dir은 아직 없는 디렉터리를 지정하세요.")

    load_dotenv(ENV_FILE)

    try:
        siren_url = check_siren_url_template(os.getenv(SIREN_URL_ENV))
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        # 분석 파일 문제로 모델 호출 비용이 버려지지 않게 초안 작성 전에 읽어 둡니다.
        analyses = json.loads(args.analyses.read_text(encoding="utf-8")) if args.analyses else None
        bundle = generate_daily_reports(payload, model=args.model, impact=not args.no_impact)

        if analyses is not None:
            for skipped in attach_analyses(bundle, analyses):
                print(f"경고: {skipped['evidence_id']} 분석을 붙이지 않았습니다. ({skipped['reason']})", file=sys.stderr)

            for added in add_impact_references(bundle):
                print(f"참고: {added['evidence_id']} 개정을 {added['domain']} 참조로 추가했습니다. "
                      f"(법령 에이전트 판단: {added['task']})", file=sys.stderr)
        write_report_files(args.output_dir, bundle, siren_url=siren_url)

        if bundle["impact_error"]:
            print(f"경고: {bundle['impact_error']}", file=sys.stderr)

        for omission in bundle["draft_omissions"]:
            print(f"참고: {omission['domain']} {omission['section']} {omission['evidence_id']} 항목은 "
                  "모델이 담당 업무와 무관하다고 판단해 리포트에서 제외했습니다.", file=sys.stderr)

        for failure in bundle["draft_failures"]:
            print(f"경고: {failure['domain']} {failure['evidence_id']} 항목은 초안 검증에 실패해 원문 발췌로 대체했습니다. "
                  f"({failure['error']})", file=sys.stderr)
    except OpenAIError as error:
        status = getattr(error, "status_code", None)
        print(f"OpenAI 호출 실패 ({type(error).__name__}, HTTP={status})", file=sys.stderr)
        return 1
    except ValidationError as error:
        for item in error.errors(include_input=False, include_context=False, include_url=False):
            print(f"근거 형식 검사 실패 ({item['loc']}): {item['msg']}", file=sys.stderr)

        return 1
    except (OSError, ValueError) as error:
        print(f"리포트 생성 실패: {error}", file=sys.stderr)
        return 1

    print(args.output_dir / "index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
