import unittest
from unittest.mock import patch

from app.agents import law_tools
from app.agents.law_tools import ACCIDENT_PREFIX, NON_DUTY_TITLE, find_applicable_articles


def row(number, title):
    return {"id": number, "law_name": "산업안전보건기준에 관한 규칙", "article_number": number, "article_title": title,
            "content": f"{title} 본문", "score": 0.5}


class FindApplicableArticlesTests(unittest.TestCase):
    def test_accident_prefix_is_removed_from_the_search_text(self):
        text = "'24년 7월 8일(월) 15:03경 경남 김해시 소재 공장에서 지게차가 넘어져 사망"

        self.assertEqual(ACCIDENT_PREFIX.sub("", text), "공장에서 지게차가 넘어져 사망")

    def test_penalty_titles_are_not_duty_articles(self):
        self.assertTrue(NON_DUTY_TITLE.search("벌칙"))
        self.assertFalse(NON_DUTY_TITLE.search("지게차의 전도 방지"))

    def test_rule_hits_come_first_then_model_picks_and_empty_slots_stay_empty(self):
        searched = [row("제400조", "벌칙"), row("제172조", "접촉의 방지"), row("제179조", "전조등 등의 설치")]
        answers = iter([law_tools._LawQueries(queries=["지게차 접촉 방지 조치"]),
                        law_tools._ArticlePicks(articles=["산업안전보건기준에 관한 규칙 제172조", "없는 조문"])])

        with patch.object(law_tools, "search_law_articles", return_value=searched), \
                patch.object(law_tools, "parse_structured", side_effect=lambda *args: next(answers)) as parse, \
                patch.object(law_tools, "law_mentions", return_value={}):
            found = find_applicable_articles(None, "'25년 1월 2일(목) 10:00경 경기 화성시 소재 공장에서 지게차에 부딪혀 사망",
                                             client=object())

        self.assertEqual([item["article_number"] for item in found], ["제172조"])
        candidates = [item["key"] for item in parse.call_args_list[1].args[3]["candidates"]]
        self.assertNotIn("산업안전보건기준에 관한 규칙 제400조", candidates)


if __name__ == "__main__":
    unittest.main()
