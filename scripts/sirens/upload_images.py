"""원본 카드 업로드 → JSON 원본이미지 객체 키 교체 → 기존 DB 이미지 키 갱신"""
import argparse
import json
from pathlib import Path

from app.sirens.images import process_images
from app.sirens.processing import RecordError
from scripts.sirens.run import pipeline_lock


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="실제 S3 업로드·JSON 저장·DB 갱신 (기본: 로컬 미리보기)")
    parser.add_argument("--input", type=Path, action="append", help="JSON 파일 또는 폴더, 반복 지정 가능 (기본: 통합 JSON과 structured)")
    parser.add_argument("--max-images", type=int, help="이번 실행의 이미지 처리 한도")
    parser.add_argument("--skip-db", action="store_true", help="업로드와 JSON 변경만 수행")
    args = parser.parse_args(argv)

    if args.max_images is not None and args.max_images < 0:
        parser.error("이미지 처리 한도는 0 이상이어야 합니다.")

    try:
        with pipeline_lock():
            summary = process_images(paths=args.input, apply=args.apply,
                                     sync_database=not args.skip_db, max_images=args.max_images)
    except KeyboardInterrupt:
        print("사용자 요청으로 중단했습니다. 재실행하면 S3 객체를 확인해 재사용합니다.", flush=True)

        return 130
    except RecordError as error:
        print(f"이미지 처리 중단: {error}", flush=True)

        return 1
    except Exception as error:
        print(f"이미지 처리 중단: {type(error).__name__}. 설정과 연결 상태를 확인하세요.")

        return 1

    print(json.dumps(summary, ensure_ascii=False, indent=2))

    return 1 if summary["failed"] or summary["database_missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
