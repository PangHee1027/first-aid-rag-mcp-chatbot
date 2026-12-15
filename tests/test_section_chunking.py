import unittest

from src.ingestion.preprocess import build_chunk_groups


class SectionBoundaryChunkingTests(unittest.TestCase):
    def test_different_sections_are_never_merged(self):
        blocks = [
            {"section": "요약문", "text": "요약문 내용입니다.", "page_number": None},
            {"section": "치료 방법", "text": "치료 방법 내용입니다.", "page_number": None},
        ]

        chunks = build_chunk_groups(blocks, max_chars=1200, overlap=150)

        self.assertEqual(len(chunks), 2)
        self.assertEqual([c["section"] for c in chunks], ["요약문", "치료 방법"])
        self.assertNotIn("치료 방법", chunks[0]["text"])
        self.assertNotIn("요약문", chunks[1]["text"])

    def test_oversized_section_splits_within_same_section(self):
        sentence = "환자의 상태를 확인하고 안전한 장소로 이동합니다. "
        blocks = [{"section": "응급처치", "text": sentence * 50, "page_number": 7}]

        chunks = build_chunk_groups(blocks, max_chars=180, overlap=40)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(c["section"] == "응급처치" for c in chunks))
        self.assertTrue(all(len(c["text"]) <= 180 for c in chunks))
        # Adjacent chunks should share text because overlap is enabled.
        self.assertTrue(any(
            chunks[i]["text"][-20:] in chunks[i + 1]["text"]
            for i in range(len(chunks) - 1)
        ))

    def test_overlap_never_crosses_section_boundary(self):
        long_a = "A섹션의 안내 문장입니다. " * 30
        blocks = [
            {"section": "섹션 A", "text": long_a, "page_number": 1},
            {"section": "섹션 B", "text": "B섹션에만 존재하는 고유 문장입니다.", "page_number": 2},
        ]

        chunks = build_chunk_groups(blocks, max_chars=160, overlap=40)
        a_chunks = [c for c in chunks if c["section"] == "섹션 A"]
        b_chunks = [c for c in chunks if c["section"] == "섹션 B"]

        self.assertGreater(len(a_chunks), 1)
        self.assertEqual(len(b_chunks), 1)
        self.assertTrue(all("B섹션에만" not in c["text"] for c in a_chunks))
        self.assertIn("B섹션에만", b_chunks[0]["text"])

    def test_consecutive_blocks_in_same_section_keep_page_provenance(self):
        blocks = [
            {"section": "치료 방법", "text": "첫 번째 페이지의 치료 내용입니다.", "page_number": 10},
            {"section": "치료 방법", "text": "두 번째 페이지의 치료 내용입니다.", "page_number": 11},
        ]

        chunks = build_chunk_groups(blocks, max_chars=1200, overlap=150)

        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["section"], "치료 방법")
        self.assertEqual(chunks[0]["page_numbers"], [10, 11])
        self.assertEqual(chunks[0]["source_block_indexes"], [1, 2])

    def test_same_section_after_another_section_starts_new_run(self):
        blocks = [
            {"section": "개요", "text": "첫 번째 개요입니다.", "page_number": None},
            {"section": "치료", "text": "치료 내용입니다.", "page_number": None},
            {"section": "개요", "text": "뒤쪽에 다시 등장한 개요입니다.", "page_number": None},
        ]

        chunks = build_chunk_groups(blocks, max_chars=1200, overlap=150)

        self.assertEqual([c["section"] for c in chunks], ["개요", "치료", "개요"])
        self.assertNotIn("치료 내용", chunks[0]["text"])
        self.assertNotIn("첫 번째 개요", chunks[2]["text"])


if __name__ == "__main__":
    unittest.main()
