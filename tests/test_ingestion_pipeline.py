import unittest

from src.ingestion.preprocess import (
    build_chunk_groups,
    detect_119_label,
    detect_situations,
    contains_contraindication,
)


class IngestionPipelineTests(unittest.TestCase):
    def test_chunk_size_limit(self):
        blocks = [{"section": "A", "text": ("응급처치 안내 문장입니다. " * 100), "page_number": 1}]
        chunks = build_chunk_groups(blocks, max_chars=500, overlap=50)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk["text"]) <= 550 for chunk in chunks))

    def test_detect_situation(self):
        self.assertIn("burn", detect_situations("화상 부위를 흐르는 물로 식힙니다.", "Burns"))

    def test_119_explicit_positive(self):
        label, reason = detect_119_label("즉시 119에 신고하세요.")
        self.assertIs(label, True)
        self.assertEqual(reason, "explicit_119_wording_candidate")

    def test_119_unknown_is_not_false(self):
        label, _ = detect_119_label("환자의 상태를 확인합니다.")
        self.assertIsNone(label)

    def test_contraindication(self):
        self.assertTrue(contains_contraindication("환자를 억지로 움직이지 마세요."))
        self.assertTrue(contains_contraindication("물집을 터뜨리지 마세요."))


if __name__ == "__main__":
    unittest.main()
