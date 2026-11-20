
import argparse
import os
import requests
import xml.etree.ElementTree as ET

from dotenv import load_dotenv

from app.paths import DATA_DIR as PROJECT_DATA_DIR, ENV_FILE


def require_live():
    parser = argparse.ArgumentParser(description="법령 원문 수집: 실제 법령 API를 조회합니다.")
    parser.add_argument("--live", action="store_true", help="실제 조회를 명시적으로 실행")
    args = parser.parse_args()

    if not args.live:
        parser.error("실제 법령 수집을 실행하려면 --live를 명시하세요.")


def main():
    # 1. 환경변수 불러오기
    load_dotenv(ENV_FILE)

    OC = os.getenv("LAW_API_OC")

    if not OC:
        raise ValueError(".env에 LAW_API_OC를 설정하세요.")

    BASE_URL = "https://www.law.go.kr/DRF"

    # 2. 저장 폴더 설정
    DATA_DIR = PROJECT_DATA_DIR / "laws"
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 3. 다운로드할 법령 목록
    law_names = [
        "산업안전보건기준에 관한 규칙",
        "산업안전보건법",
        "산업안전보건법 시행령",
        "산업안전보건법 시행규칙",
        "한국산업안전보건공단법",
        "한국산업안전보건공단법 시행령"
    ]

    # 4. 법령별 다운로드
    for law_name in law_names:
        if (DATA_DIR / f"{law_name}.xml").exists():
            print(f"기존 원문 보존: {law_name}")
            
        print(f"\n{'=' * 50}")
        print(f"법령 검색: {law_name}")

        try:
            # 법령 검색 API
            search_response = requests.get(
                f"{BASE_URL}/lawSearch.do",
                params={
                    "OC": OC,
                    "target": "law",
                    "type": "XML",
                    "query": law_name,
                    "display": 100
                },
                timeout=30
            )

            search_response.raise_for_status()

            root = ET.fromstring(search_response.content)

            # 정확한 법령명 검색
            law_id = None
            law_mst = None

            for law in root.findall(".//law"):
                name = law.findtext("법령명한글")

                if name and name.strip() == law_name:
                    law_id = law.findtext("법령ID")
                    law_mst = law.findtext("법령일련번호")
                    break

            if not law_id or not law_mst:
                print(f"검색 실패: {law_name}")
                continue

            print(f"법령 ID: {law_id}")
            print(f"법령 MST: {law_mst}")

            output_path = DATA_DIR / f"{law_name}_{law_mst}.xml"

            if output_path.exists():
                print(f"이미 수집한 법령 버전: {output_path.name}")
                continue

            # 법령 본문 API
            detail_response = requests.get(
                f"{BASE_URL}/lawService.do",
                params={
                    "OC": OC,
                    "target": "law",
                    "type": "XML",
                    "MST": law_mst
                },
                timeout=60
            )

            detail_response.raise_for_status()

            # XML 검증
            detail_root = ET.fromstring(detail_response.content)

            articles = detail_root.findall(".//조문단위")

            if not articles:
                print(f"조문 데이터 없음: {law_name}")
                print(detail_response.text[:500])
                continue

            # XML 저장
            with output_path.open("xb") as f:
                f.write(detail_response.content)

            print(f"다운로드 완료: {output_path.name}")
            print(f"조문 수: {len(articles)}")

        except (requests.RequestException, ET.ParseError, OSError) as e:
            print(f"오류 발생 ({law_name}): {e}")

    print(f"\n{'=' * 50}")
    print("법령 다운로드 작업 종료")

if __name__ == "__main__":
    require_live()
    main()
