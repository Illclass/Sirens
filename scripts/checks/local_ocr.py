"""Prepare public OCR weights, or recognize one image locally without LLM/DB calls."""
import argparse
import json
import shutil
import tarfile
import tempfile
from pathlib import Path

import requests

from app.ocr.local import (
    DETECTION_MODEL, RECOGNITION_MODEL, MODEL_FILES, model_root, run_local_ocr,
)


def prepare_models() -> None:
    root = model_root()
    root.mkdir(parents=True, exist_ok=True)
    for name in (DETECTION_MODEL, RECOGNITION_MODEL):
        target = root / name
        if all((target / filename).is_file() for filename in MODEL_FILES):
            print(f"준비됨: {target}")
            continue
        if target.exists():
            raise FileExistsError(f"불완전한 모델 폴더를 확인하세요: {target}")
        url = (
            "https://paddle-model-ecology.bj.bcebos.com/paddlex/"
            f"official_inference_model/paddle3.0.0/{name}_infer.tar"
        )
        print(f"모델 다운로드: {name}", flush=True)
        with tempfile.TemporaryDirectory(dir=root) as temp:
            temp = Path(temp)
            archive = temp / "model.tar"
            with requests.get(url, stream=True, timeout=(15, 120)) as response:
                response.raise_for_status()
                with archive.open("wb") as output:
                    for chunk in response.iter_content(1024 * 1024):
                        output.write(chunk)
            unpacked = temp / "unpacked"
            with tarfile.open(archive) as bundle:
                bundle.extractall(unpacked, filter="data")
            candidates = [p.parent for p in unpacked.rglob("inference.yml")]
            if len(candidates) != 1 or not all(
                (candidates[0] / filename).is_file() for filename in MODEL_FILES
            ):
                raise ValueError(f"모델 파일 구성이 올바르지 않습니다: {name}")
            shutil.move(str(candidates[0]), target)
        print(f"저장: {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-models", action="store_true", help="모델만 다운로드")
    parser.add_argument("--image", type=Path)
    parser.add_argument("--output", type=Path, help="OCR JSON 저장; 기존 파일 덮어쓰기 불가")
    args = parser.parse_args()
    if args.prepare_models:
        if args.image or args.output:
            parser.error("모델 다운로드와 이미지 OCR은 별도 실행하세요.")
        prepare_models()
        return
    if not args.image:
        parser.error("--image 또는 --prepare-models가 필요합니다.")
    if args.output and args.output.exists():
        parser.error("기존 OCR 결과는 덮어쓰지 않습니다.")
    result = run_local_ocr(args.image)
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
    print(result["prepared"]["text"])
    errors = result["prepared"]["validation"]["errors"]
    if errors:
        parser.exit(1, "검수 필요: " + "; ".join(error["message"] for error in errors) + "\n")


if __name__ == "__main__":
    main()
