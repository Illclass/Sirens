import unittest

from app.sirens.accident_types import match_accident_type


class AccidentTypeMatchingTests(unittest.TestCase):
    def test_estimated_suffix_and_spacing_match_only_registered_base(self):
        for value in ("질식(추정)", "질식 (추정)", " 질식 ( 추정 ) "):
            with self.subTest(value=value):
                self.assertEqual(match_accident_type(value, {"질식": 9}), "질식")

        self.assertEqual(match_accident_type("감전(추정)", ["감전", "질식"]), "감전")

    def test_exact_database_label_has_priority(self):
        candidates = {"질식": 1, "질식(추정)": 2}
        self.assertEqual(match_accident_type("질식(추정)", candidates), "질식(추정)")

    def test_unknown_qualifiers_null_and_missing_base_are_not_guessed(self):
        for value in (None, [], "", "추정", "질식(미상)", "질식(확정)", "질식(추정)(추정)",
                      "감전(추정)", "질식 또는 감전", "질식(추정) 또는 감전"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "unregistered_accident_type"):
                match_accident_type(value, {"질식": 9})


if __name__ == "__main__":
    unittest.main()
