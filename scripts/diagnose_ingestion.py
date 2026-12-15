
from pathlib import Path
from html.parser import HTMLParser
import json
import re


ROOT = Path.cwd()
EXTERNAL_DIR = ROOT / "data" / "raw" / "external"
PROCESSED_DIR = ROOT / "data" / "processed"


class VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.title_parts = []
        self.skip_depth = 0
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth += 1
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip_depth = max(0, self.skip_depth - 1)
        elif tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
        if not self.skip_depth:
            self.parts.append(data)

    def result(self):
        clean = lambda s: re.sub(r"\s+", " ", s).strip()
        return clean(" ".join(self.title_parts)), clean(" ".join(self.parts))


def inspect_html():
    print("\n========== RAW HTML 검사 ==========")

    if not EXTERNAL_DIR.exists():
        print("외부 문서 폴더가 없습니다.")
        return

    for path in sorted(EXTERNAL_DIR.glob("*.html")):
        raw = path.read_text(encoding="utf-8", errors="replace")

        parser = VisibleTextParser()
        parser.feed(raw)
        title, text = parser.result()

        print(f"\n[{path.name}]")
        print(f"파일 크기: {len(raw):,}자")
        print(f"페이지 제목: {title}")
        print(f"추출 텍스트: {len(text):,}자")
        print(f"본문 미리보기: {text[:700]}")
        print(f"HTML 원문 미리보기: {raw[:300]}")


def inspect_jsonl(filename):
    path = PROCESSED_DIR / filename

    print(f"\n========== {filename} 검사 ==========")

    if not path.exists():
        print("파일이 없습니다.")
        return

    records = []

    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    print("JSON 파싱 오류가 있는 행 발견")
                    
    print(f"전체 레코드 수: {len(records)}")

    for i, obj in enumerate(records[:5]):
        print(f"\n--- 레코드 {i + 1} ---")
        print("최상위 키:", list(obj.keys()))

        metadata = obj.get("metadata", {})
        print("메타데이터:", metadata)

        candidates = []

        def collect(data, prefix=""):
            if isinstance(data, dict):
                for key, value in data.items():
                    collect(value, f"{prefix}.{key}" if prefix else key)
            elif isinstance(data, str) and len(data) > 50:
                candidates.append((len(data), prefix, data))

        collect(obj)

        for length, key, value in sorted(
            candidates, reverse=True
        )[:2]:
            print(f"텍스트 필드: {key}")
            print(f"텍스트 길이: {length:,}자")
            print(f"미리보기: {value[:500]}")


if __name__ == "__main__":
    inspect_html()
    inspect_jsonl("documents.jsonl")
    inspect_jsonl("chunks.jsonl")
