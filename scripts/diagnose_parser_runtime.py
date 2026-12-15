from pathlib import Path
import inspect
import re
import sys

# Allow this script to be run directly from the project's scripts/ folder.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from bs4 import BeautifulSoup
import src.ingestion.parse as parser

ROOT = PROJECT_ROOT
RAW = ROOT / "data" / "raw" / "external"

FILES = [
    "EXT-02_Airway_Obstruction.html",
    "EXT-09_Heat_Illness.html",
]


def node_info(soup, selector):
    node = soup.select_one(selector)
    if node is None:
        print(f"  {selector}: NOT FOUND")
        return
    text = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
    print(
        f"  {selector}: tag={node.name}, chars={len(text)}, "
        f"id={node.get('id')!r}, class={node.get('class')!r}"
    )
    print(f"    preview={text[:350]}")


def inspect_file(filename):
    path = RAW / filename
    print("\n" + "=" * 90)
    print(filename)
    if not path.exists():
        print(f"MISSING: {path}")
        return

    raw = path.read_bytes()
    try:
        html = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        html = raw.decode("cp949", errors="replace")
    soup = BeautifulSoup(html, "html.parser")

    if "EXT-09" in filename:
        selectors = [
            "#sub-content",
            "#sub-content .board-contents",
            "#sub-content .content",
            "#sub-content li.content",
            "#sub-content #print-content",
            ".sub-content.main .content",
            ".sub-content.main #print-content",
        ]
    else:
        selectors = [
            "#sub-content",
            "#sub-content .data-content",
            "#sub-content .data-content #print-content",
            "#sub-content .data-content [id^='contentsDiv']",
            "#sub-content #print-content",
        ]

    print("DOM candidates:")
    for selector in selectors:
        node_info(soup, selector)

    if "EXT-02" in filename:
        root = soup.select_one("#sub-content .data-content")
        if root:
            sections = root.select("[id^='contentsDiv']")
            print(f"  numbered sections under data-content: {len(sections)}")
            for section in sections[:20]:
                text = re.sub(r"\s+", " ", section.get_text(" ", strip=True)).strip()
                heading = section.find(["h2", "h3", "h4", "h5", "h6"])
                heading_text = heading.get_text(" ", strip=True) if heading else "(no heading)"
                print(f"    id={section.get('id')} heading={heading_text!r} chars={len(text)}")

    blocks, title, warnings = parser._html_blocks(html)
    print("\nACTIVE PARSER OUTPUT:")
    print(f"  parser_module={parser.__file__}")
    print(f"  title={title}")
    print(f"  block_count={len(blocks)} total_chars={sum(len(b.get('text', '')) for b in blocks)}")
    print(f"  warnings={warnings}")
    for index, block in enumerate(blocks[:20], 1):
        text = block.get("text", "")
        print(
            f"  block[{index}] section={block.get('section')!r} "
            f"chars={len(text)} type={block.get('block_type')!r}"
        )
        print(f"    preview={text[:250]}")


def main():
    parser_path = Path(parser.__file__)
    source = parser_path.read_text(encoding="utf-8")
    print("ACTIVE PARSER FILE:", parser_path.resolve())
    print("SOURCE CONTAINS 1200:", "1200" in source)
    for line_no, line in enumerate(source.splitlines(), 1):
        if "1200" in line or "[:" in line or "contentsDiv" in line:
            print(f"  L{line_no}: {line.strip()}")

    inspect_file(FILES[0])
    inspect_file(FILES[1])


if __name__ == "__main__":
    main()
