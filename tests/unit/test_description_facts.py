"""본문 근거 검증과 기존 값·벡터 보존을 확인합니다."""
import unittest
from unittest.mock import Mock, patch

from app.ocr.validation import (
    DescriptionFacts, FactBatch, FactItem, QuotedValue, extract_facts_batch,
    facts_key, validated_facts,
)
from app.ocr.structure import GroundedSirenData, structure_ocr


TEXT = "경기 고양시 소재 건물에서 사다리를 이용해 내려오던 중 떨어져 사망."


def facts(region="경기 고양시", cause="사다리", quote=TEXT):
    return DescriptionFacts(
        region=QuotedValue(value=region, quote=quote),
        cause_object=QuotedValue(value=cause, quote=quote),
    )


class DescriptionFactsTests(unittest.TestCase):
    def test_requires_actual_value_and_actual_contiguous_quote(self):
        self.assertEqual(validated_facts(TEXT, facts()), {"지역": "경기 고양시", "기인물": "사다리"})
        self.assertIsNone(validated_facts(TEXT, facts(cause="안전대"))["기인물"])
        self.assertEqual(validated_facts(TEXT, facts(quote="만들어 낸 근거")), {"지역": "경기 고양시", "기인물": None})
        self.assertEqual(validated_facts(TEXT, facts(region="경기도 고양시"))["지역"], "경기 고양시")
        self.assertEqual(validated_facts(TEXT, facts(region="건물"))["지역"], "경기 고양시")
        quoted = facts(quote="'경기 고양시 소재'", cause=None)
        self.assertEqual(validated_facts(TEXT, quoted)["지역"], "경기 고양시")

    def test_ambiguous_or_unmentioned_objects_remain_null(self):
        empty = facts(region=None, cause=None, quote=None)
        self.assertEqual(validated_facts("작업 중 떨어져 사망", empty), {"지역": None, "기인물": None})

    def test_batch_key_mismatch_and_duplicate_keys_are_rejected(self):
        key = facts_key(TEXT)
        item = FactItem(key="0", **facts().model_dump())
        client = Mock()
        response = client.chat.completions.parse.return_value
        response.choices = [Mock(message=Mock(parsed=FactBatch(items=[item])))]
        result = extract_facts_batch({key: TEXT}, client)
        self.assertEqual(result[key]["values"]["기인물"], "사다리")
        response.choices[0].message.parsed = FactBatch(items=[item, item])
        with self.assertRaises(ValueError):
            extract_facts_batch({key: TEXT}, client)
        response.choices[0].message.parsed = FactBatch(items=[])
        with self.assertRaises(ValueError):
            extract_facts_batch({key: TEXT}, client)

    def test_new_structure_uses_same_call_and_does_not_save_evidence_fields(self):
        parsed = GroundedSirenData(
            제목=None, 업종="건설업", 재해유형="떨어짐", 지역="경기 고양시", 기인물="사다리",
            지역근거=TEXT, 기인물근거=TEXT, 사고날짜="2026-11-10", 사고시간="09:22",
            배포날짜="2026-11-11", 배포시간="17:00", 내용=TEXT, 예방대책=["대책"],
        )
        client = Mock()
        client.chat.completions.parse.return_value.choices = [Mock(message=Mock(parsed=parsed))]
        raw = {"images": [{"name": "card", "inferResult": "SUCCESS", "fields": [{"inferText": TEXT}]}]}
        with patch("app.ocr.structure.OpenAI", return_value=client), patch.dict("os.environ", {"OPENAI_API_KEY": "offline"}):
            result = structure_ocr(raw, accident_types=["떨어짐"])
        self.assertEqual((result.지역, result.기인물), ("경기 고양시", "사다리"))
        self.assertNotIn("지역근거", result.model_dump())
        self.assertNotIn("기인물근거", result.model_dump())
        self.assertEqual(client.chat.completions.parse.call_count, 1)
        options = client.chat.completions.parse.call_args.kwargs
        self.assertEqual((options["model"], options["reasoning_effort"]), ("gpt-6-luna", "none"))
        self.assertNotIn("temperature", options)

    def test_prompt_uses_db_candidates_and_rejects_null_or_unknown_type(self):
        parsed = GroundedSirenData(
            제목=None, 업종="건설업", 재해유형="떨어짐", 사고날짜="2026-11-10", 사고시간="09:22",
            배포날짜="2026-11-11", 배포시간="17:00", 내용=TEXT, 예방대책=["대책"],
        )
        raw = {"images": [{"name": "card", "inferResult": "SUCCESS", "fields": [{"inferText": TEXT}]}]}
        client = Mock()
        client.chat.completions.parse.return_value.choices = [Mock(message=Mock(parsed=parsed))]
        with patch("app.ocr.structure.OpenAI", return_value=client), \
             patch.dict("os.environ", {"OPENAI_API_KEY": "offline"}):
            structure_ocr(raw, accident_types=["떨어짐", "부딪힘"])
            prompt = client.chat.completions.parse.call_args.kwargs["messages"][0]["content"]
            self.assertIn('["떨어짐", "부딪힘"]', prompt)

            for invalid in (None, "목록밖유형"):
                parsed.재해유형 = invalid
                with self.assertRaisesRegex(ValueError, "unregistered_accident_type"):
                    structure_ocr(raw, accident_types=["떨어짐", "부딪힘"])

    def test_structure_accepts_estimated_base_without_removing_original_uncertainty(self):
        text = "작업 중 질식으로 추정되는 사고 발생."
        parsed = GroundedSirenData(
            제목=None, 업종="기타업", 재해유형="질식(추정)", 사고날짜="2026-11-17", 사고시간="09:22",
            배포날짜="2026-11-17", 배포시간="17:00", 내용=text, 예방대책=["환기"],
        )
        raw = {"images": [{"name": "card", "inferResult": "SUCCESS", "fields": [{"inferText": text}]}]}
        client = Mock()
        client.chat.completions.parse.return_value.choices = [Mock(message=Mock(parsed=parsed))]
        with patch("app.ocr.structure.OpenAI", return_value=client), \
             patch.dict("os.environ", {"OPENAI_API_KEY": "offline"}):
            result = structure_ocr(raw, accident_types=["질식"])
        self.assertEqual(result.재해유형, "질식(추정)")
        self.assertEqual(result.내용, text)
        prompt = client.chat.completions.parse.call_args.kwargs["messages"][0]["content"]
        self.assertIn("추정 표현도 삭제", prompt)

    def test_empty_candidates_fail_before_api_client_creation(self):
        raw = {"images": [{"name": "card", "inferResult": "SUCCESS", "fields": [{"inferText": TEXT}]}]}
        with patch("app.ocr.structure.OpenAI") as client:
            with self.assertRaisesRegex(ValueError, "empty_accident_types"):
                structure_ocr(raw, accident_types=[])
        client.assert_not_called()

    def test_other_records_quote_cannot_fill_this_record(self):
        other = "전남 여수시에서 지게차가 전도되어 깔려 사망."
        item = FactItem(key="0", **facts(region="전남 여수시", cause="지게차", quote=other).model_dump())
        client = Mock()
        client.chat.completions.parse.return_value.choices = [Mock(message=Mock(parsed=FactBatch(items=[item])))]
        values = extract_facts_batch({"hash-for-this-record": TEXT}, client)
        self.assertEqual(values["hash-for-this-record"]["values"], {"지역": "경기 고양시", "기인물": None})

    def test_abbreviated_location_keeps_printed_name_without_expansion(self):
        text = "경기 김포 소재 사업장에서 사고 발생"
        result = validated_facts(text, facts(region="경기 김포", cause=None, quote=text))
        self.assertEqual(result["지역"], "경기 김포")
        self.assertIsNone(validated_facts("경기 공장 소재", facts(region="경기 공장", cause=None, quote="경기 공장 소재"))["지역"])
        text = "경기 여주시 소재 생수 제조 사업장"
        result = validated_facts(text, facts(region="경기 여주", cause=None, quote=text))
        self.assertEqual(result["지역"], "경기 여주시")
