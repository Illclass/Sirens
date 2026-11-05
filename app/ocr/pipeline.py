import json
import uuid
from pathlib import Path

from app.paths import DATA_DIR
from app.collectors.kosha import get_downloaded_images
from app.ocr.clova import run_clova_ocr
from app.ocr.structure import structure_ocr

# 이미지 폴더
IMAGE_DIR = DATA_DIR / "sirens/downloaded_cards"

# 결과 저장 폴더
OUTPUT_DIR = DATA_DIR / "sirens/structured"

RAW_DIR = DATA_DIR / "sirens/raw"


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    # 1. 수집 완료된 이미지 조회
    downloaded = get_downloaded_images()

    # 2. 아직 구조화하지 않은 이미지만 선택
    pending = []

    for item in downloaded:
        image_path = Path(item["local_image_path"])

        if not image_path.is_absolute():
            image_path = DATA_DIR.parent / image_path

        output_path = OUTPUT_DIR / f"{image_path.stem}.json"

        if not output_path.exists():
            pending.append((image_path, item))

    # 최대 5장 처리
    image_items = pending

    if not image_items:
        print("새롭게 처리할 이미지가 없습니다.")
        return

    print(f"총 {len(image_items)}장 처리 시작\n")

    success = 0
    failed = 0

    for index, (image_path, item) in enumerate(image_items, start=1):
        print(f"[{index}/{len(image_items)}] {image_path.name}")

        try:
            # 3. CLOVA OCR
            raw_path = RAW_DIR / f"{image_path.stem}.json"

            # 기존 OCR 결과가 있다면 재사용
            if raw_path.exists():
                raw = json.loads(
                    raw_path.read_text(encoding="utf-8")
                )
            else:
                raw = run_clova_ocr(image_path)

                raw_path.write_text(
                    json.dumps(raw, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

            # 4. GPT-4o-mini 구조화
            result = structure_ocr(raw)
            data = result.model_dump()

            # 5. 원본 URL 연결
            data["이미지링크"] = item["source_image_url"]

            # 6. 고정 UUID 생성
            data["id"] = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    item["source_image_url"]
                )
            )

            # 7. 구조화 JSON 저장
            output_path = OUTPUT_DIR / f"{image_path.stem}.json"

            output_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            success += 1
            print(f"  성공: {output_path.name}\n")

        except Exception as error:
            failed += 1
            print(f"  실패: {type(error).__name__}: {error}\n")

    print("===== 처리 결과 =====")
    print(f"성공: {success}장")
    print(f"실패: {failed}장")



if __name__ == "__main__":
    main()
