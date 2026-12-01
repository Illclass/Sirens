"""사고 그림 고르기(기인물 → 작업 단어 → 재해유형 → 일반)와 주소 만들기를 확인합니다."""
import unittest
from pathlib import Path

from app.reports.agent_illustrations import (ILLUSTRATIONS, TYPE_DEFAULTS, choose_illustration, illustration_fields,
                                             illustration_for, refresh_illustration)

BASE = "https://cdn.example.test/illustrations/"


def case(**fields):
    return {"cause_object": None, "description": "", "title": "", "accident_type": None, **fields}


class IllustrationTests(unittest.TestCase):
    def test_cause_object_wins_and_same_type_breaks_ties(self):
        self.assertEqual(choose_illustration(case(cause_object="지게차", accident_type="부딪힘"))[0]["code"], "forklift")
        # 같은 장비라도 재해유형이 같은 그림을 고릅니다.
        self.assertEqual(choose_illustration(case(cause_object="지게차", accident_type="깔림·뒤집힘"))[0]["code"],
                         "forklift_tipover")
        # 긴 단어가 먼저입니다('이동식비계'가 '비계'보다 먼저).
        self.assertEqual(choose_illustration(case(cause_object="이동식비계", accident_type="떨어짐"))[0]["code"],
                         "mobile_scaffold")

    def test_equipment_scene_must_match_the_accident_type(self):
        # 판넬 깔림 사고에 '판넬 설치 중 떨어짐' 장면을 쓰지 않고 깔림 기본 그림을 씁니다.
        self.assertEqual(choose_illustration(case(cause_object="판넬", accident_type="깔림·뒤집힘")),
                         (next(i for i in ILLUSTRATIONS if i["code"] == "crush"), "accident_type"))
        # 기본 그림이 없는 유형(질식)은 장비 그림을 그대로 씁니다.
        self.assertEqual(choose_illustration(case(cause_object="저장탱크", accident_type="질식"))[0]["code"], "tank_confined")

    def test_falls_back_to_work_word_then_type_then_general(self):
        item, by = choose_illustration(case(description="채광창을 밟아 바닥으로 떨어져 사망", accident_type="떨어짐"))
        self.assertEqual((item["code"], by), ("skylight", "work_keyword"))
        item, by = choose_illustration(case(description="작업 중 넘어짐", accident_type="끼임"))
        self.assertEqual((item["code"], by), ("caught", "accident_type"))
        item, by = choose_illustration(case(description="작업 중", accident_type="빠짐·익사"))
        self.assertEqual((item["code"], by), ("general", "general"))

    def test_url_needs_the_base_url(self):
        self.assertIsNone(illustration_for(case(cause_object="사다리"), base_url=""))
        value = illustration_for(case(cause_object="사다리", accident_type="떨어짐"), base_url=BASE)
        self.assertEqual(value, {"code": "ladder", "name": "사다리 떨어짐", "url": BASE + "ladder-v1.webp",
                                 "matched_by": "cause_object"})

    def test_code_is_kept_without_address_and_restores_the_same_picture(self):
        fields = illustration_fields(case(cause_object="지게차", accident_type="깔림·뒤집힘"), base_url="")
        self.assertEqual(fields, {"illustration_code": "forklift_tipover", "illustration": None})
        # 저장된 값만으로는 다른 그림이 골라질 항목이라도 코드가 있으면 처음 그림으로 되살립니다.
        entry = {"accident_type": "깔림·뒤집힘", "report": {"title": "작업 중 사고"}, **fields}
        restored = refresh_illustration(entry, base_url=BASE)
        self.assertEqual(restored["illustration"]["url"], BASE + "forklift_tipover-v1.webp")
        self.assertEqual(restored["illustration"]["matched_by"], "stored")
        self.assertIsNone(refresh_illustration(restored, base_url="")["illustration"])
        self.assertEqual(refresh_illustration(restored, base_url="")["illustration_code"], "forklift_tipover")

    def test_every_default_and_file_name_is_in_the_set(self):
        codes = {item["code"] for item in ILLUSTRATIONS}
        self.assertTrue(set(TYPE_DEFAULTS.values()) | {"general"} <= codes)
        self.assertEqual(len(codes), len(ILLUSTRATIONS))
        self.assertTrue(all(item["file"] == f"{item['code']}-v1.webp" for item in ILLUSTRATIONS))


if __name__ == "__main__":
    unittest.main()
