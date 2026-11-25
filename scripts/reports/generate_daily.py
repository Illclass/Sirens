"""저장된 근거 JSON으로 분야별 일일 리포트 HTML을 생성합니다."""
import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
from openai import OpenAIError
from pydantic import ValidationError

from app.paths import ENV_FILE
from app.reports.drafting import DEFAULT_MODEL, generate_daily_reports
from app.reports.render import render_daily_report, render_index


def _write_reports(output_dir, bundle):
    output_dir.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output_dir.parent, prefix=".report-") as staging:
        directory = Path(staging)

        for domain in bundle["reports"]:
            (directory / f"{domain}.html").write_text(render_daily_report(bundle, domain), encoding="utf-8")

        (directory / "index.html").write_text(render_index(bundle), encoding="utf-8")
        (directory / "reports.json").write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        directory.rename(output_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="일일 근거 JSON")
    parser.add_argument("--output-dir", type=Path, required=True, help="결과를 저장할 새 디렉터리")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="OpenAI 구조화 출력 모델")
    args = parser.parse_args(argv)

    if args.output_dir.exists() or args.output_dir.is_symlink():
        parser.error("--output-dir은 아직 없는 디렉터리를 지정하세요.")

    load_dotenv(ENV_FILE)

    try:
        payload = json.loads(args.input.read_text(encoding="utf-8"))
        bundle = generate_daily_reports(payload, model=args.model)
        _write_reports(args.output_dir, bundle)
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
