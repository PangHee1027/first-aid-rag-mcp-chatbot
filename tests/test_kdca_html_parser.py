import unittest
from src.ingestion.parse import _html_blocks


class KdcaHtmlParserV2Tests(unittest.TestCase):
    def test_standard_kdca_page_extracts_each_numbered_section(self):
        html = """<html><head><title>기도폐쇄 | 국가건강정보포털</title></head><body>
        <div id='global-nav'>주메뉴 건강정보</div>
        <div id='sub-content' class='sub-content main'>
          <div class='contents-wrap'><div class='data-content'>
            <h2>심폐소생술(이물질에 의한 기도폐쇄의 처치)</h2>
            <div id='contentsDiv1' class='contents-Div'><h3>요약문</h3><p>심각한 기도폐쇄 증상이 있으면 즉시 처치해야 합니다.</p></div>
            <div id='contentsDiv2' class='contents-Div'><h3>개요</h3><p>기도가 막히면 호흡이 어려워질 수 있습니다.</p></div>
            <div id='contentsDiv3' class='contents-Div'><h3>치료 방법</h3><p>다른 사람에게 119 신고를 부탁하고 등 두드리기를 시행합니다.</p><p>효과가 없으면 복부 밀어내기를 시행합니다.</p></div>
            <div id='contentsDiv4' class='contents-Div'><h3>참고문헌</h3><p>관련 참고문헌입니다.</p></div>
          </div></div>
        </div></body></html>"""
        blocks, title, warnings = _html_blocks(html)
        self.assertEqual([b['section'] for b in blocks], ['요약문', '개요', '치료 방법', '참고문헌'])
        self.assertGreater(sum(len(b['text']) for b in blocks), 100)
        self.assertIn('119 신고', ' '.join(b['text'] for b in blocks))
        self.assertNotIn('주메뉴', ' '.join(b['text'] for b in blocks))
        self.assertIn('HTML_LAYOUT: KDCA_data_content', warnings)

    def test_monthly_article_uses_li_content_not_board_contents(self):
        html = """<html><head><title>온열질환 | 국가건강정보포털</title></head><body>
        <div id='sub-content' class='title'>이달의 건강정보</div>
        <div class='sub-content main'><ul><li id='thtimtCntntsClInfo_711' class='content'>
          <h4>열사병부터 열탈진까지</h4>
          <p>온열질환은 두통과 어지러움을 일으킬 수 있습니다.</p>
          <p>의식 저하가 나타나면 즉시 응급 도움을 요청해야 합니다.</p>
        </li></ul></div></body></html>"""
        blocks, _, warnings = _html_blocks(html)
        text = ' '.join(b['text'] for b in blocks)
        self.assertIn('온열질환은 두통', text)
        self.assertIn('응급 도움', text)
        self.assertIn('HTML_LAYOUT: KDCA_monthly_content', warnings)

    def test_no_artificial_1200_character_truncation(self):
        long_text = '응급처치 안내 문장입니다. ' * 250
        html = f"""<html><head><title>테스트</title></head><body>
        <div id='sub-content'><div class='data-content'>
        <div id='contentsDiv1'><h3>치료 방법</h3><p>{long_text}</p></div>
        </div></div></body></html>"""
        blocks, _, _ = _html_blocks(html)
        self.assertGreater(len(blocks[0]['text']), 1200)

    def test_nested_numbered_sections_are_not_duplicated(self):
        html = """<html><head><title>테스트</title></head><body>
        <div id='sub-content'><div class='data-content'>
          <div id='contentsDiv1'><h3>개요</h3><p>바깥 본문입니다.</p>
            <div id='contentsDiv2'><h3>중첩</h3><p>중첩 본문입니다.</p></div>
          </div>
        </div></div></body></html>"""
        blocks, _, _ = _html_blocks(html)
        text = ' '.join(b['text'] for b in blocks)
        self.assertEqual(text.count('중첩 본문입니다'), 1)


if __name__ == '__main__':
    unittest.main()
