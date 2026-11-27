"""저장된 reports.json으로 일일 리포트 HTML을 다시 만듭니다. OpenAI와 DB는 호출하지 않습니다."""
import argparse
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from app.paths import ENV_FILE
from app.reports.render import SIREN_URL_ENV, check_siren_url_template, write_report_files


def _check_bundle(bundle):
    """렌더링 전에 reports.json의 최상위 형식을 확인합니다.

    입력: reports.json을 읽은 객체
    출력: 없음. 일일 리포트 형식이 아니면 ValueError를 냅니다.
    """

    if not isinstance(bundle, dict) or bundle.get("mode") != "daily":
        raise ValueError("일일 리포트의 reports.json이 아닙니다.")

    for key in ("period", "reports", "evidence"):
        if not isinstance(bundle.get(key), dict):
            raise ValueError(f"reports.json에 {key} 항목이 없습니다.")

    if not bundle["reports"]:
        raise ValueError("reports.json에 담당 분야가 없습니다.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="generate_daily가 만든 reports.json")
    parser.add_argument("--output-dir", type=Path, required=True, help="결과를 저장할 새 디렉터리")
    args = parser.parse_args(argv)

    if args.output_dir.exists() or args.output_dir.is_symlink():
        parser.error("--output-dir은 아직 없는 디렉터리를 지정하세요.")

    load_dotenv(ENV_FILE)

    try:
        siren_url = check_siren_url_template(os.getenv(SIREN_URL_ENV))
        bundle = json.loads(args.input.read_text(encoding="utf-8"))
        _check_bundle(bundle)
        write_report_files(args.output_dir, bundle, siren_url=siren_url)
    except KeyError as error:
        print(f"reports.json 형식이 현재 렌더러와 맞지 않습니다 (누락된 키: {error})", file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError) as error:
        print(f"리포트 렌더링 실패: {error}", file=sys.stderr)
        return 1

    print(args.output_dir / "index.html")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
