import unittest

from scripts.moel.press.body import restore_symbols


class PressBodyTests(unittest.TestCase):
    def test_restores_only_attachment_confirmed_symbols_and_preserves_paragraphs(self):
        body = (
            "기관에서는 적극 실천한 기업과 기관을 발굴？포상해 지속 가능한 녹색 경영 문화를 확산한다.\n\n"
            "신청했나요?"
        )
        reference = "기관에서는 적극 실천한 기업과 기관을\n발굴･포상해 지속 가능한 녹색 경영 문화를 확산한다."

        self.assertEqual(restore_symbols(body, [reference]), body.replace("발굴？포상", "발굴･포상"))

    def test_leaves_a_symbol_when_attachments_disagree_or_have_no_matching_context(self):
        body = "기관에서는 적극 실천한 기업과 기관을 발굴？포상해 지속 가능한 녹색 경영 문화를 확산한다."

        self.assertEqual(restore_symbols(body, [
            body.replace("？", "･"),
            body.replace("？", "·"),
        ]), body)
        self.assertEqual(restore_symbols(body, ["지역사회를 위해 노력한 기업을 발굴･포상해 지원한다."]), body)
