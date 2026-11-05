"""Explicit single-image paid CLOVA check; no stored sample is overwritten."""
import argparse
import json
from pathlib import Path

from app.ocr.clova import run_clova_ocr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--output", type=Path, help="새 결과 파일; 기존 파일 덮어쓰기 불가")
    args = parser.parse_args()
    if not args.live:
        parser.error("유료 OCR을 호출하려면 --live를 명시하세요.")
    if args.output and args.output.exists():
        parser.error("기존 OCR 결과는 덮어쓰지 않습니다.")
    result = run_clova_ocr(args.image)
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
    texts = [field['inferText'] for image in result['images']
             for field in image.get('fields', []) if field.get('inferText')]
    print(' '.join(texts))


if __name__ == "__main__":
    main()
