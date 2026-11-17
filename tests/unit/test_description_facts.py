"""본문 근거 검증과 기존 값·벡터 보존을 확인합니다."""
import unittest
from unittest.mock import Mock, patch

from app.ocr.facts import (
    DescriptionFacts, FactBatch, FactItem, QuotedValue, extract_facts_batch,
    facts_key, validated_facts,
)
from app.ocr.structure import GroundedSirenData, structure_ocr
from scripts.sirens.enrich import fill_blanks, verify_record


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

    def test_fills_only_blanks_and_preserves_body_vector_and_existing_region(self):
        old = {"id": "fixed", "내용": TEXT, "지역": "기존 지역", "기인물": "  ", "예방대책": ["그대로"]}
        new = fill_blanks(old, validated_facts(TEXT, facts()))
        verify_record(old, new)
        self.assertEqual(new["지역"], "기존 지역")
        self.assertEqual(new["기인물"], "사다리")
        self.assertEqual(old["기인물"], "  ")
        db = {"id": "fixed", "description": TEXT, "embedding": "[0.1,0.2]", "region": None, "cause_object": None}
        result = fill_blanks(db, validated_facts(TEXT, facts()), database=True)
        verify_record(db, result, database=True)
        self.assertEqual(result["embedding"], db["embedding"])
        with self.assertRaises(ValueError):
            verify_record(db, {**result, "embedding": "[0.3]"}, database=True)
        with self.assertRaises(ValueError):
            verify_record(db, {**result, "cause_object": "지게차"}, database=True)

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
            result = structure_ocr(raw)
        self.assertEqual((result.지역, result.기인물), ("경기 고양시", "사다리"))
        self.assertNotIn("지역근거", result.model_dump())
        self.assertNotIn("기인물근거", result.model_dump())
        self.assertEqual(client.chat.completions.parse.call_count, 1)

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

    def test_commit_failure_restores_json_bytes_from_backup(self):
        import json
        import tempfile
        from contextlib import contextmanager
        from pathlib import Path
        from scripts.sirens import enrich

        class Connection:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            @contextmanager
            def transaction(self):
                yield
                raise RuntimeError("검증용 커밋 실패")

            def execute(self, *args):
                return Mock(fetchall=lambda: [])

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data = root / "data"
            path = data / "sirens/all_accidents.json"
            path.parent.mkdir(parents=True)
            old = {"id": "same", "내용": TEXT, "지역": None, "기인물": None}
            raw = json.dumps([old], ensure_ascii=False).encode()
            path.write_bytes(raw)
            new = {**old, "지역": "경기 고양시", "기인물": "사다리"}
            before = {"same": {"id": "same", "description": TEXT, "region": None, "cause_object": None}}
            after = {"same": {**before["same"], "region": "경기 고양시", "cause_object": "사다리"}}
            with patch.object(enrich, "DATA_DIR", data), patch.object(enrich, "PROJECT_ROOT", root), \
                 patch.object(enrich.psycopg, "connect", return_value=Connection()), \
                 patch.object(enrich, "snapshot", side_effect=[before, after]), \
                 patch.object(enrich, "table_counts", return_value={"sirens": 1}), \
                 patch.object(enrich, "fill_database", return_value=1), \
                 patch.dict("os.environ", {"DATABASE_URL": "offline"}):
                with self.assertRaisesRegex(RuntimeError, "커밋 실패"):
                    enrich.apply_updates({path: raw}, {path: [old]}, before, {path: [new]}, after)
            self.assertEqual(path.read_bytes(), raw)
