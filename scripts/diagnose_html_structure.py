#!/usr/bin/env python3
"""Inspect the DOM structure of downloaded KDCA HTML pages.

Run from the project root:
    python scripts/diagnose_html_structure.py > html_structure.txt

This script is diagnostic only; it does not modify source files.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
HTML_DIR = ROOT / "data" / "raw" / "external"
TARGET_PREFIXES = ("EXT-02", "EXT-03", "EXT-04", "EXT-09")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def clean_text(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def node_label(node) -> str:
    node_id = node.get("id") or ""
    classes = node.get("class") or []
    if isinstance(classes, str):
        classes = classes.split()
    cls = ".".join(str(x) for x in classes[:5])
    return f"<{node.name} id='{node_id}' class='{cls}'>"


def inspect(path: Path) -> None:
    raw = path.read_bytes()
    try:
        html_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        html_text = raw.decode("cp949", errors="replace")

    soup = BeautifulSoup(html_text, "html.parser")
    title = clean_text(soup.title) if soup.title else ""

    # Remove scripts/styles only for text sizing; keep layout containers intact.
    text_soup = BeautifulSoup(html_text, "html.parser")
    for node in text_soup.find_all(["script", "style", "noscript", "svg", "iframe"]):
        node.decompose()

    body = text_soup.body or text_soup
    print("\n" + "=" * 90)
    print(path.name)
    print(f"title={title[:250]}")
    print(f"raw_bytes={len(raw):,}, body_text_chars={len(clean_text(body)):,}")

    print("\n[Known semantic/content selectors]")
    selectors = [
        "main", "article", "[role='main']", "#contents", "#content",
        "#container", ".contents", ".content", ".view_cont", ".cont_area",
        ".health_cont", ".sub_cont", ".detail_cont", ".view_area",
    ]
    seen = set()
    for selector in selectors:
        for node in text_soup.select(selector)[:3]:
            txt = clean_text(node)
            key = (node.name, node.get("id"), tuple(node.get("class", [])) if isinstance(node.get("class"), list) else node.get("class"), txt[:120])
            if key in seen:
                continue
            seen.add(key)
            print(f"{selector:22} chars={len(txt):6,} {node_label(node)}")
            print(f"  preview={txt[:260]}")

    print("\n[Headings]")
    for node in text_soup.find_all(["h1", "h2", "h3", "h4"]):
        txt = clean_text(node)
        if txt:
            parent = node.parent
            print(f"{node.name}: {txt[:140]} | parent={node_label(parent)}")

    print("\n[Largest div/section elements]")
    candidates = []
    for node in text_soup.find_all(["div", "section", "article", "main"]):
        txt = clean_text(node)
        if len(txt) >= 300:
            candidates.append((len(txt), node, txt))
    candidates.sort(key=lambda item: item[0], reverse=True)

    printed_texts = set()
    count = 0
    for size, node, txt in candidates:
        fingerprint = txt[:250]
        if fingerprint in printed_texts:
            continue
        printed_texts.add(fingerprint)
        print(f"chars={size:6,} {node_label(node)}")
        print(f"  preview={txt[:320]}")
        count += 1
        if count >= 10:
            break


if __name__ == "__main__":
    files = sorted(
        p for p in HTML_DIR.glob("*.html")
        if p.name.startswith(TARGET_PREFIXES)
    )
    if not files:
        print(f"No target HTML files found in: {HTML_DIR}")
    for file_path in files:
        inspect(file_path)
