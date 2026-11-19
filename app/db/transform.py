import json
import uuid

from app.paths import DATA_DIR
from app.db.sirens_images import image_key


def transform_siren(data: dict) -> dict:
    """기존/신규 사이렌 JSON을 DB 컬럼 형식으로 변환"""

    return {
        "id": data.get("id") or str(
            uuid.uuid5(uuid.NAMESPACE_URL, "sirens:" + data["제목"])
        ),
        "title": data.get("제목"),
        "region": data.get("지역") or data.get("region"),
        "industry": data.get("업종"),
        "accident_type": data.get("재해유형"),
        "cause_object": data.get("기인물") or data.get("cause_object"),
        "accident_date": data.get("사고날짜"),
        "accident_time": data.get("사고시간"),
        "published_date": data.get("배포날짜"),
        "published_time": data.get("배포시간"),
        "description": data.get("내용"),
        "prevention_measures": data.get("예방대책", []),
        "source_image_url": data.get("이미지링크"),
        "image_key": image_key(data),
        "embedding": None,
        "collection": data.get("수집정보", {}),
    }


if __name__ == "__main__":
    # 테스트할 JSON 파일 하나 지정
    json_path = next(
        (DATA_DIR / "sirens/structured").glob("*.json")
    )

    data = json.loads(json_path.read_text(encoding="utf-8"))

    converted = transform_siren(data)

    print(json.dumps(converted, ensure_ascii=False, indent=2))
