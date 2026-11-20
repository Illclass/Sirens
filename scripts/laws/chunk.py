
import xml.etree.ElementTree as ET
import json

from app.paths import DATA_DIR
from scripts.laws.compare import save_changes

def main():
    data_dir = DATA_DIR / "laws"
    output_dir = DATA_DIR / "chunked_laws"
    output_dir.mkdir(parents=True, exist_ok=True)

    for xml_path in sorted(data_dir.glob("*.xml")):
        
        # MST가 없는 기존 XML 파일은 제외
        if not xml_path.stem.rsplit("_", 1)[-1].isdigit():
            continue

        tree = ET.parse(xml_path)
        root = tree.getroot()

        law_name, law_mst = xml_path.stem.rsplit("_", 1)

        # 해당 법령의 전체 조문 가져오기
        articles = root.findall(".//조문단위")
        chunks = []

        print(f"\n법령: {xml_path.stem}")
        print(f"전체 조문단위 수: {len(articles)}")

        for article in articles:

            # 장·절 등 실제 조문이 아닌 요소 제외
            if article.findtext("조문여부") != "조문":
                continue

            # 법령 기본정보 추출
            number = article.findtext("조문번호")
            branch = article.findtext("조문가지번호")
            title = article.findtext("조문제목")

            law_id = root.findtext("./기본정보/법령ID")
            law_key = root.get("법령키")
            promulgation_date = root.findtext("./기본정보/공포일자")
            promulgation_number = root.findtext("./기본정보/공포번호")
            effective_date = root.findtext("./기본정보/시행일자")
            article_effective_date = article.findtext("조문시행일자")

            if not number:
                print("조문번호 누락")
                continue

            # 가지번호 포함
            article_number = f"제{number}조"

            if branch and branch != "0":
                article_number += f"의{branch}"

            # 조문·항·호·목 추출
            contents = []

            for element in article.iter():
                if element.tag in [
                    "조문내용",
                    "항내용",
                    "호내용",
                    "목내용"
                ]:
                    if element.text and element.text.strip():
                        contents.append(element.text.strip())

            full_content = "\n".join(contents)

            if not full_content:
                continue

            # 조문 하나를 딕셔너리로 생성
            chunk = {
                "law_name": law_name,
                "law_mst": law_mst,
                "law_id": law_id,
                "law_key": law_key,
                "promulgation_date": promulgation_date,
                "promulgation_number": promulgation_number,
                "effective_date": effective_date,
                "article_number": article_number,
                "article_title": title,
                "content": full_content,
                "article_effective_date": article_effective_date
            }

            # 리스트에 조문 추가
            chunks.append(chunk)

        # 법령 하나의 모든 조문을 JSON으로 저장
        output_path = output_dir / f"{xml_path.stem}.json"

        if output_path.exists():
            print(f"기존 청크 보존: {output_path.name}")
        else:
            with output_path.open("x", encoding="utf-8") as f:
                json.dump(chunks, f, ensure_ascii=False, indent=2)

            print(f"{xml_path.stem}: {len(chunks)}개 저장 완료")

        if not chunks:
            continue

        # 동일 법령의 이전 버전 탐색
        previous_versions = []

        for previous_path in output_dir.glob("*.json"):
            if previous_path == output_path:
                continue

            with previous_path.open(encoding="utf-8") as f:
                previous_chunks = json.load(f)

            if not previous_chunks:
                continue

            previous = previous_chunks[0]
            current = chunks[0]

            if previous["law_id"] != current["law_id"]:
                continue

            previous_date = previous.get("promulgation_date")
            current_date = current.get("promulgation_date")

            if not previous_date or not current_date:
                continue

            if previous_date < current_date:
                previous_versions.append(
                    (previous_date, previous_path)
                )

        if not previous_versions:
            print("비교 가능한 이전 법령 버전 없음")
            continue

        # 공포일이 가장 최근인 이전 버전 선택
        latest_date = max(date for date, _ in previous_versions)

        candidates = [
            path for date, path in previous_versions
            if date == latest_date
        ]

        if len(candidates) != 1:
            print("이전 버전이 여러 개여서 자동 비교를 건너뜁니다.")
            continue

        previous_path = candidates[0]
        old_mst = previous_path.stem.rsplit("_", 1)[-1]

        changes_dir = DATA_DIR / "law_changes"
        changes_path = changes_dir / f"{law_name}_{old_mst}_{law_mst}.json"

        save_changes(previous_path, output_path, changes_path)

if __name__ == "__main__":
    main()
