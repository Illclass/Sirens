import json
import uuid
from pathlib import Path

from app.paths import DATA_DIR
from app.db.sirens_lookup import open_siren_database, is_duplicate, load_accident_types
from app.sirens_processing import (
    FailureHistory, RecordError, fingerprint, save_json, validate_attempts,
)
from app.collectors.kosha.collector import get_downloaded_images
from app.ocr.local import ENGINE, prepare_local_ocr, run_local_ocr
from app.ocr.structure import structure_ocr
from app.ocr.validation import RecordNormalizer

# 이미지 폴더
IMAGE_DIR = DATA_DIR / "sirens/downloaded_cards"

# 결과 저장 폴더
OUTPUT_DIR = DATA_DIR / "sirens/structured"

RAW_DIR = DATA_DIR / "sirens/raw_local"


def main(*, max_images: int | None = None, max_attempts: int = 3,
         retry_failed: bool = False) -> dict:
    validate_attempts(max_attempts)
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

    summary = {
        "pending": len(pending),
        "processed": 0,
        "succeeded": 0,
        "failed": 0,
        "deferred": 0,
        "skipped": len(downloaded) - len(pending),
        "duplicates": 0,
        "held": 0,
        "errors": [],
    }

    if not pending or max_images == 0:
        summary["deferred"] = len(pending)
        print(f"이번 실행에서 처리할 이미지가 없습니다. 대기: {len(pending)}장")
        return summary

    history = FailureHistory(
        OUTPUT_DIR.parent / "failures/ocr.json", max_attempts,
        retry_failed=retry_failed,
    )
    # DB 조회가 실패하면 OCR·LLM을 호출하지 않습니다. 수집 상태와 무관하게 재확인합니다.
    image_items = []
    with open_siren_database() as connection:
        accident_types = list(load_accident_types(connection))
        for image_path, item in pending:
            source = item["source_image_url"]
            record_id = str(uuid.uuid5(uuid.NAMESPACE_URL, source))
            if is_duplicate(connection, record_id, source, image_path.stem):
                summary["duplicates"] += 1
                summary["skipped"] += 1
                history.clear(source)
            else:
                image_items.append((image_path, item))
    if image_items and not accident_types:
        raise ValueError("DB에 등록된 재해유형 후보가 없습니다.")

    normalizer = RecordNormalizer()
    for image_path, item in image_items:
        source = item["source_image_url"]
        version = "unreadable"
        stage = "ocr"
        try:
            version = fingerprint(image_path.read_bytes())
            if history.held(source, version):
                summary["held"] += 1
                print(f"OCR·구조화 보류: {image_path.name} (재시도 한도 도달)")
                continue
            if max_images is not None and summary["processed"] >= max_images:
                summary["deferred"] += 1
                continue
            summary["processed"] += 1
            print(f"처리: {image_path.name}")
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
            stage = "structure"
            result = structure_ocr(raw, accident_types=accident_types)
            if result.재해유형 not in accident_types:
                raise RecordError("unregistered_accident_type")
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

            stage = "publish"
            save_json(output_path, data)
            history.clear(source)

            summary["succeeded"] += 1
            print(f"  성공: {output_path.name}\n")

        except Exception as error:
            if history.held(source, version):
                summary["held"] += 1
                continue
            row = history.fail(source, version, stage, error)
            summary["failed"] += 1
            summary["errors"].append({"image": image_path.name, **row})
            print(f"  실패: {row['reason']} ({row['error_type']})")

    print("===== 처리 결과 =====")
    print(f"성공: {summary['succeeded']}장")
    print(f"실패: {summary['failed']}장")
    print(f"중복: {summary['duplicates']}장, 보류: {summary['held']}장")
    print(f"다음 실행 대기: {summary['deferred']}장")

    return summary


if __name__ == "__main__":
    result = main()
    raise SystemExit(1 if result["failed"] or result["held"] else 0)
