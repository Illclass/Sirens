import json
import os
import tempfile
import uuid
from pathlib import Path

from app.paths import DATA_DIR
from app.collectors.kosha.collector import get_downloaded_images
from app.ocr.local import ENGINE, prepare_local_ocr, run_local_ocr
from app.ocr.structure import structure_ocr
from app.ocr.validation import RecordNormalizer

# 이미지 폴더
IMAGE_DIR = DATA_DIR / "sirens/downloaded_cards"

# 결과 저장 폴더
OUTPUT_DIR = DATA_DIR / "sirens/structured"

RAW_DIR = DATA_DIR / "sirens/raw_local"


def save_json(path: Path, data: dict):
    """중단되더라도 미완성 JSON이 처리 완료 파일로 남지 않게 저장합니다."""
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.stem}-",
            suffix=".tmp",
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(data, temporary, ensure_ascii=False, indent=2)
            temporary.flush()
            os.fsync(temporary.fileno())

        os.replace(temporary_path, path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main(*, max_images: int | None = None) -> dict:
    if max_images is not None and (
        type(max_images) is not int or max_images < 0
    ):
        raise ValueError("OCR 처리 제한은 0 이상의 정수여야 합니다.")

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

    image_items = pending if max_images is None else pending[:max_images]

    summary = {
        "pending": len(pending),
        "processed": len(image_items),
        "succeeded": 0,
        "failed": 0,
        "deferred": len(pending) - len(image_items),
        "errors": [],
    }

    if not image_items:
        print(f"이번 실행에서 처리할 이미지가 없습니다. 대기: {len(pending)}장")
        return summary

    print(f"총 {len(image_items)}장 처리 시작\n")
    normalizer = RecordNormalizer()

    for index, (image_path, item) in enumerate(image_items, start=1):
        print(f"[{index}/{len(image_items)}] {image_path.name}")

        try:
            # 3. 로컬 한국어 PP-OCRv5 (기존 CLOVA 캐시와 분리)
            raw_path = RAW_DIR / f"{image_path.stem}.json"

            # 기존 OCR 결과가 있다면 재사용
            if raw_path.exists():
                raw = json.loads(
                    raw_path.read_text(encoding="utf-8")
                )
            else:
                raw = run_local_ocr(image_path)

                save_json(raw_path, raw)

            if raw.get("engine") != ENGINE:
                raise ValueError(f"로컬 OCR 캐시의 엔진을 확인하세요: {raw_path}")

            # 기존 캐시도 원본 필드에서 최신 영역 정리·검증을 적용합니다.
            raw = prepare_local_ocr(raw, image_path)
            save_json(raw_path, raw)

            for warning in raw.get("prepared", {}).get("warnings", []):
                print(f"  참고: {warning['message']}")

            # 4. GPT-4o-mini 구조화
            result = structure_ocr(raw)
            data = result.model_dump()

            # 5. 원본 URL 연결
            data["이미지링크"] = item["source_image_url"]
            data["수집정보"] = {
                key: item[key]
                for key in (
                    "post_id", "post_ids", "attachment_id", "source_filename",
                    "sha256", "collected_at",
                )
                if key in item
            }

            # 6. 고정 UUID 생성
            data["id"] = str(
                uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    item["source_image_url"]
                )
            )

            # 7. 구조화 JSON 저장
            # 기존 게시판·원본·사고 이미지 필드도 신규 JSON에 계속 유지합니다.
            data = normalizer.normalize(data, collected=item)
            output_path = OUTPUT_DIR / f"{image_path.stem}.json"

            save_json(output_path, data)

            summary["succeeded"] += 1
            print(f"  성공: {output_path.name}\n")

        except Exception as error:
            summary["failed"] += 1
            summary["errors"].append({
                "image": image_path.name,
                "error_type": type(error).__name__,
            })

            # API 오류에는 인증정보가 포함될 수 있어 원문을 출력하지 않습니다.
            message = str(error) if isinstance(
                error, (ValueError, FileNotFoundError)
            ) else "단계별 설정과 연결 상태를 확인하세요."

            print(f"  실패: {type(error).__name__}: {message}\n")

    print("===== 처리 결과 =====")
    print(f"성공: {summary['succeeded']}장")
    print(f"실패: {summary['failed']}장")
    print(f"다음 실행 대기: {summary['deferred']}장")

    return summary


if __name__ == "__main__":
    result = main()
    raise SystemExit(1 if result["failed"] else 0)
