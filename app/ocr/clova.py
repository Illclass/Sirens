
import json
import os
import time
import uuid
from pathlib import Path

import requests
from app.paths import ENV_FILE
from dotenv import load_dotenv



def run_clova_ocr(image_path: str | Path) -> dict:
    load_dotenv(ENV_FILE)
    image_path = Path(image_path)

    if not image_path.is_file():
        raise FileNotFoundError(f"이미지가 없습니다: {image_path}")

    ocr_url = os.getenv("CLOVA_OCR_URL")
    ocr_secret = os.getenv("CLOVA_OCR_SECRET")

    if not ocr_url or not ocr_secret:
        raise ValueError("CLOVA OCR 환경변수를 확인하세요.")

    if not ocr_url.startswith("https://"):
        raise ValueError("CLOVA_OCR_URL은 https://로 시작해야 합니다.")

    image_format = image_path.suffix.lower().lstrip(".")

    if image_format == "jpg":
        image_format = "jpeg"

    if image_format not in {"png", "jpeg"}:
        raise ValueError("지원하지 않는 이미지 형식입니다.")

    message = {
        "version": "V2",
        "requestId": str(uuid.uuid4()),
        "timestamp": int(time.time() * 1000),
        "lang": "ko",
        "images": [
            {
                "format": image_format,
                "name": image_path.stem,
            }
        ],
    }

    headers = {
        "X-OCR-SECRET": ocr_secret,
    }

    with image_path.open("rb") as image_file:
        response = requests.post(
            ocr_url,
            headers=headers,
            data={"message": json.dumps(message)},
            files={
                "file": (image_path.name, image_file)
            },
            timeout=60,
        )

    response.raise_for_status()
    result = response.json()

    if not result.get("images"):
        raise ValueError("CLOVA OCR 응답에 이미지 결과가 없습니다.")

    for image in result["images"]:
        if image.get("inferResult") != "SUCCESS":
            raise RuntimeError(
                f"CLOVA OCR 처리 실패: {image.get('message')}"
            )

    return result
