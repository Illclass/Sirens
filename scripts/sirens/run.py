from app.collectors.kosha import collect_sirens
from app.ocr.pipeline import main as run_ocr
from app.db.insert import main as run_insert


def main():
    # 1. 신규 이미지 수집
    result = collect_sirens()

    if result.status == "failed":
        raise RuntimeError(f"KOSHA 수집 실패: {result.errors}")

    # 2. 미처리 이미지 OCR 및 LLM 구조화
    run_ocr()

    # 3. 신규 사고 임베딩 및 DB 저장
    run_insert()

    print("전체 파이프라인 실행 완료")


if __name__ == "__main__":
    main()