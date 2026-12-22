"""입법·행정예고 '주요내용' 원문을 담당자 리포트에 읽기 좋게 풀어 쓰는지 확인합니다."""
import unittest

from app.reports.render.domain import _original_changes, parse_major_changes

NOTICE = """가. (제1장 총칙) 정의·적용범위 신설, 이 훈령과「노동감독관 수사규칙」의 역할분담, 집무자세 보완, 기피·회피 규정 신설
나. (제4장 신고사건 등의 처리) 신고사건 처리원칙, 접수·관할·조사, 조사결과 처리 등에 대해 규정, 신고사건 전문위원회 규정 신설 등 개편
다. (제5장 범죄수사에 관한 특례) 현행 구속영장신청기준, 출국금지 관련 조항은 수사규칙에 따르므로, 이 훈령에서 삭제 등 정비"""


class OriginalChangesTests(unittest.TestCase):
    def test_chapters_become_headings_and_changes_split_at_action_words(self):
        groups = parse_major_changes(NOTICE)

        self.assertEqual([group["heading"] for group in groups],
                         ["제1장 총칙", "제4장 신고사건 등의 처리", "제5장 범죄수사에 관한 특례"])
        self.assertEqual(groups[0]["points"], ["정의·적용범위 신설", "이 훈령과「노동감독관 수사규칙」의 역할분담, 집무자세 보완",
                                               "기피·회피 규정 신설"])
        # '규정'의 대상인 명사 조각들은 한 항목으로 남깁니다.
        self.assertEqual(groups[1]["points"][0], "신고사건 처리원칙, 접수·관할·조사, 조사결과 처리 등에 대해 규정")
        # 동작 말 없이 이어지는 문장은 끝까지 한 항목입니다.
        self.assertEqual(len(groups[2]["points"]), 1)

    def test_notes_attach_to_the_item_and_plain_text_stays_as_lines(self):
        groups = parse_major_changes("가. 명칭을 산업보건지도사로 수정(안 제5호)\n* 산업안전보건법 개정 내용 반영\n나. 수수료를 분할하여 징수(안 제5호)")

        self.assertEqual(groups[0]["notes"], ["산업안전보건법 개정 내용 반영"])
        self.assertEqual(groups[1]["points"], ["수수료를 분할하여 징수(안 제5호)"])
        self.assertEqual(parse_major_changes("근로감독관을 노동감독관으로 변경하는 한편,\n직급을 상향 조정하려는 것임.")[0]["points"],
                         ["근로감독관을 노동감독관으로 변경하는 한편,", "직급을 상향 조정하려는 것임."])
        self.assertEqual(parse_major_changes(None), [])

    def test_only_ganada_letters_are_bullets(self):
        # '예) …'·'주) …'는 글머리가 아니라 원문 그대로 둡니다.
        self.assertEqual(parse_major_changes("예) 산업안전보건법 시행령 일부 개정")[0]["points"], ["예) 산업안전보건법 시행령 일부 개정"])
        groups = parse_major_changes("가. 명칭을 수정\n주) 시행일은 공포 후 6개월")
        self.assertEqual(groups[0]["points"], ["명칭을 수정", "주) 시행일은 공포 후 6개월"])

    def test_commas_inside_quotes_within_brackets_do_not_split(self):
        # 따옴표 안 조각이 동작 말('신설')로 끝나도 괄호가 닫히기 전에는 나누지 않습니다.
        groups = parse_major_changes('가. 조문("정의 신설, 서식 삭제")을 정비, 신고 기한을 연장')

        self.assertEqual(groups[0]["points"], ['조문("정의 신설, 서식 삭제")을 정비', "신고 기한을 연장"])
        self.assertEqual(parse_major_changes('가. "보고, 신고" 절차를 통합, 기한을 연장')[0]["points"],
                         ['"보고, 신고" 절차를 통합', "기한을 연장"])

    def test_markup_marks_new_and_removed_items_and_has_no_ai_tag(self):
        markup = _original_changes({"major_changes": NOTICE})

        self.assertIn('<span class="report-sub-label">원문 주요내용</span>', markup)
        self.assertIn('<strong class="report-original-heading">제1장 총칙</strong>', markup)
        self.assertIn('<span class="report-original-tag">신설</span>정의·적용범위 신설', markup)
        self.assertIn('<span class="report-original-tag">삭제</span>', markup)
        self.assertNotIn("report-ai-tag", markup)
        self.assertEqual(_original_changes({"major_changes": ""}), "")


if __name__ == "__main__":
    unittest.main()
