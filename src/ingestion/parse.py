#!/usr/bin/env python3
"""Parse official PDF/HTML source files into normalized document records.

Run from the project root:
    python -m src.ingestion.parse

Inputs:
    data/source_catalog.csv
    data/raw/external/<files listed in source_catalog.csv>

Outputs:
    data/processed/documents.jsonl
    data/processed/parse_report.csv

The parser preserves source/page/section information. It does not provide OCR;
image-only/scanned PDFs are reported for manual OCR or replacement with a
text-accessible official source.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import datetime
from html import unescape
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "data" / "source_catalog.csv"
RAW_DIR = ROOT / "data" / "raw" / "external"
OUTPUT_DIR = ROOT / "data" / "processed"
OUTPUT_JSONL = OUTPUT_DIR / "documents.jsonl"
REPORT_CSV = OUTPUT_DIR / "parse_report.csv"


def now_local() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_catalog(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Source catalog not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError(f"Source catalog is empty: {path}")
        required = {"doc_id", "filename", "title", "source_type", "source_url"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Missing required catalog columns: {', '.join(sorted(missing))}")
        rows = []
        for row in reader:
            normalized = {str(k): (v or "").strip() for k, v in row.items() if k}
            if normalized.get("doc_id"):
                rows.append(normalized)
    return rows


def locate_source(row: dict[str, str], raw_dir: Path) -> Path | None:
    """Find exact catalog filename; allow the downloader's PDF landing-page fallback."""
    expected = raw_dir / row["filename"]
    if expected.is_file():
        return expected

    doc_id = row["doc_id"]
    candidates = [p for p in raw_dir.glob(f"{doc_id}*") if p.is_file()]
    candidates = [p for p in candidates if p.name.lower() not in {"download_report.csv", "readme.txt"}]
    if not candidates:
        return None

    # Prefer an actual PDF. If the download script saved only a landing page,
    # use it but preserve the fact that it is HTML in the output metadata.
    candidates.sort(key=lambda p: (0 if p.suffix.lower() == ".pdf" else 1, p.name.lower()))
    return candidates[0]


def normalize_text(value: str) -> str:
    value = unescape(value or "")
    value = value.replace("\u00a0", " ").replace("\u200b", "")
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def _clean_node_text(node: Any) -> str:
    """Extract visible text from a BeautifulSoup node without running scripts."""
    # `get_text(" ")` keeps inline text together (e.g. words split by <span> tags).
    return normalize_text(node.get_text(" ", strip=True))


def _clone_clean_node(node: Any) -> Any:
    """Return a cleaned BeautifulSoup clone so the source DOM is not mutated."""
    from bs4 import BeautifulSoup  # type: ignore

    fragment = BeautifulSoup(str(node), "html.parser")
    root = fragment.find(True)
    if root is None:
        return fragment

    for unwanted in root.find_all([
        "script", "style", "noscript", "svg", "iframe", "nav", "footer",
        "header", "button", "form", "input", "select", "option", "aside",
    ]):
        unwanted.decompose()

    # Remove only clearly non-article utility elements inside the cloned node.
    for element in list(root.find_all(True)):
        marker = " ".join([
            str(element.get("id", "")),
            " ".join(element.get("class", [])) if isinstance(element.get("class"), list)
            else str(element.get("class", "")),
        ]).lower()
        if any(token in marker for token in ("breadcrumb", "pagination", "quickmenu", "sns-share", "share-area")):
            element.decompose()
    return root


def _extract_kdca_section_blocks(content_root: Any) -> list[dict[str, Any]]:
    """Extract each numbered contentsDiv section in a KDCA disease/treatment page."""
    section_nodes = [
        tag for tag in content_root.find_all(True)
        if tag.name in {"div", "section"}
        and re.fullmatch(r"contentsDiv\d+", str(tag.get("id", "")))
    ]

    # Keep outermost numbered sections only, to avoid duplicate nested text.
    top_level_nodes = []
    for node in section_nodes:
        ancestor = node.parent
        nested = False
        while ancestor is not None and ancestor is not content_root:
            if re.fullmatch(r"contentsDiv\d+", str(ancestor.get("id", ""))):
                nested = True
                break
            ancestor = ancestor.parent
        if not nested:
            top_level_nodes.append(node)

    blocks: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for node in top_level_nodes:
        heading = node.find(["h1", "h2", "h3", "h4", "h5", "h6"])
        section_name = _clean_node_text(heading) if heading else str(node.get("id", "본문"))
        copied_node = _clone_clean_node(node)
        for copied_heading in copied_node.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
            copied_heading.decompose()
        text = _clean_node_text(copied_node)
        if len(text) < 2:
            continue
        key = (section_name, text)
        if key in seen:
            continue
        seen.add(key)
        blocks.append({
            "section": section_name[:200],
            "text": text,
            "page_number": None,
            "block_type": "html_section",
        })
    return blocks


def _extract_container_block(container: Any, section_name: str) -> list[dict[str, Any]]:
    """Extract one article container, excluding its heading and utility controls."""
    copied = _clone_clean_node(container)
    heading = copied.find(["h1", "h2", "h3", "h4", "h5", "h6"])
    detected_section = _clean_node_text(heading) if heading else section_name
    if heading:
        heading.decompose()
    text = _clean_node_text(copied)
    if not text:
        return []
    return [{
        "section": (detected_section or section_name or "본문")[:200],
        "text": text,
        "page_number": None,
        "block_type": "html_article",
    }]


def _html_blocks(html_text: str) -> tuple[list[dict[str, Any]], str, list[str]]:
    try:
        from bs4 import BeautifulSoup  # type: ignore
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("BeautifulSoup is required. Run: pip install -r requirements-ingestion.txt") from exc

    # Important: identify the source's real content container BEFORE removing
    # any global elements. Mutating the full soup first can detach or remove
    # the target element on pages with nested navigation/utility wrappers.
    soup = BeautifulSoup(html_text, "html.parser")
    title = normalize_text(soup.title.get_text(" ", strip=True)) if soup.title else ""
    blocks: list[dict[str, Any]] = []
    layout = "generic_html"

    # Layout A: KDCA National Health Information Portal disease/treatment page.
    kdca_content = (
        soup.select_one("#sub-content .data-content")
        or soup.select_one(".sub-content.main .data-content")
        or soup.select_one(".data-content")
    )
    if kdca_content is not None:
        blocks = _extract_kdca_section_blocks(kdca_content)
        if not blocks:
            blocks = _extract_container_block(kdca_content, title or "건강정보 본문")
        if blocks:
            layout = "KDCA_data_content"

    # Layout B: KDCA monthly health information. The inspected live HTML uses
    # a list item `.sub-content.main li.content`; some variants use board-contents
    # or print-content instead.
    if not blocks:
        monthly_candidates = (
            soup.select_one(".sub-content.main li.content")
            or soup.select_one("#sub-content li.content")
            or soup.select_one(".sub-content.main .board-contents")
            or soup.select_one("#sub-content .board-contents")
            or soup.select_one(".sub-content.main #print-content")
        )
        if monthly_candidates is not None:
            blocks = _extract_container_block(monthly_candidates, title or "건강정보 본문")
            if blocks:
                layout = "KDCA_monthly_content"

    # Generic fallback. Do not accept the tiny site-wide <article> used by KDCA.
    if not blocks:
        for node in soup.find_all([
            "script", "style", "noscript", "svg", "iframe", "nav", "footer",
            "header", "button", "form", "input", "select", "option", "aside",
        ]):
            node.decompose()
        selectors = [
            "main", "article", "#contents", "#content", "#container .contents",
            ".view_cont", ".cont_area", ".health_cont", ".article-content",
        ]
        candidates = []
        for selector in selectors:
            candidates.extend(soup.select(selector))
        candidates = [node for node in candidates if len(_clean_node_text(node)) >= 200]
        container = max(candidates, key=lambda node: len(_clean_node_text(node))) if candidates else (soup.body or soup)
        blocks = _extract_container_block(container, title or "본문")
        if blocks:
            layout = "generic_html"

    warnings: list[str] = [f"HTML_LAYOUT: {layout}"]
    total_chars = sum(len(block["text"]) for block in blocks)
    if total_chars < 200:
        warnings.append(
            "LOW_TEXT_VOLUME: HTML extraction produced fewer than 200 characters; "
            "inspect page structure or JavaScript rendering."
        )
    if not blocks:
        warnings.append("NO_TEXT_EXTRACTED: no content blocks found in HTML.")
    return blocks, title, warnings

def parse_html(path: Path) -> tuple[list[dict[str, Any]], str, list[str], str]:
    raw = path.read_bytes()
    # BeautifulSoup handles the most common encodings; decode fallback is kept for error messages.
    try:
        html_text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        html_text = raw.decode("cp949", errors="replace")
    blocks, title, warnings = _html_blocks(html_text)
    if not blocks:
        warnings.append("NO_TEXT_EXTRACTED: no content blocks found in HTML.")
    return blocks, title, warnings, "BeautifulSoup"


def parse_pdf(path: Path) -> tuple[list[dict[str, Any]], str, list[str], str]:
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError("pypdf is required. Run: pip install -r requirements-ingestion.txt") from exc

    reader = PdfReader(str(path))
    blocks: list[dict[str, Any]] = []
    page_errors: list[str] = []
    for page_index, page in enumerate(reader.pages, start=1):
        try:
            page_text = normalize_text(page.extract_text() or "")
        except Exception as exc:  # one malformed page should not discard the whole PDF
            page_text = ""
            page_errors.append(f"PAGE_{page_index}_EXTRACTION_ERROR: {type(exc).__name__}: {exc}")
        if page_text:
            for paragraph in re.split(r"\n{2,}", page_text):
                paragraph = normalize_text(paragraph)
                if paragraph:
                    blocks.append({
                        "section": f"PDF p.{page_index}",
                        "text": paragraph,
                        "page_number": page_index,
                        "block_type": "pdf_paragraph",
                    })
    warnings: list[str] = list(page_errors)
    if not blocks:
        warnings.append("NO_TEXT_EXTRACTED: PDF may be scanned/image-only; OCR or a text-accessible source is required.")
    elif sum(len(b["text"]) for b in blocks) < 500:
        warnings.append("LOW_TEXT_VOLUME: PDF yielded fewer than 500 characters; inspect whether pages are missing or scanned.")
    metadata = getattr(reader, "metadata", None)
    pdf_title = normalize_text(getattr(metadata, "title", "") or "") if metadata else ""
    return blocks, pdf_title, warnings, "pypdf"


def build_document(row: dict[str, str], path: Path) -> tuple[dict[str, Any], list[str]]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        blocks, embedded_title, warnings, engine = parse_pdf(path)
        detected_type = "pdf"
    elif suffix in {".html", ".htm"}:
        blocks, embedded_title, warnings, engine = parse_html(path)
        detected_type = "html"
    else:
        raise ValueError(f"Unsupported file extension: {suffix or '(none)'}")

    text = "\n\n".join(block["text"] for block in blocks).strip()
    if not text:
        warnings.append("EMPTY_DOCUMENT: extracted text is empty.")

    try:
        source_file = str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        source_file = str(path.resolve())

    document = {
        "doc_id": row.get("doc_id", ""),
        "title": row.get("title", "") or embedded_title,
        "embedded_title": embedded_title,
        "category": row.get("category", ""),
        "publisher": row.get("publisher", ""),
        "source_type": detected_type,
        "catalog_source_type": row.get("source_type", ""),
        "audience": row.get("audience", ""),
        "updated_at": row.get("updated_at", ""),
        "source_url": row.get("source_url", ""),
        "download_url": row.get("download_url", ""),
        "rag_use": row.get("rag_use", ""),
        "license_or_usage_note": row.get("license_or_usage_note", ""),
        "catalog_priority": row.get("priority", ""),
        "source_status": row.get("status", ""),
        "source_file": source_file,
        "source_sha256": sha256_file(path),
        "extraction_engine": engine,
        "extracted_at": now_local(),
        "text": text,
        "blocks": blocks,
        "warnings": warnings,
    }
    return document, warnings


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_report(path: Path, rows: list[dict[str, str]]) -> None:
    fields = ["doc_id", "title", "status", "source_file", "text_chars", "block_count", "warnings", "error"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run(catalog_path: Path, raw_dir: Path, output_jsonl: Path, report_csv: Path) -> int:
    rows = read_catalog(catalog_path)
    documents: list[dict[str, Any]] = []
    reports: list[dict[str, str]] = []

    for index, row in enumerate(rows, start=1):
        doc_id = row.get("doc_id", f"DOC-{index:03d}")
        print(f"[{index}/{len(rows)}] {doc_id}: ", end="", flush=True)
        source_path = locate_source(row, raw_dir)
        if source_path is None:
            message = f"Source file not found under {raw_dir} (expected {row.get('filename', '')})"
            print("MISSING")
            reports.append({"doc_id": doc_id, "title": row.get("title", ""), "status": "MISSING", "source_file": "", "text_chars": "0", "block_count": "0", "warnings": "", "error": message})
            continue
        try:
            document, warnings = build_document(row, source_path)
            documents.append(document)
            status = "PARSED_WITH_WARNINGS" if warnings else "PARSED"
            print(f"{status} ({len(document['text'])} chars, {len(document['blocks'])} blocks)")
            reports.append({
                "doc_id": doc_id,
                "title": row.get("title", ""),
                "status": status,
                "source_file": document["source_file"],
                "text_chars": str(len(document["text"])),
                "block_count": str(len(document["blocks"])),
                "warnings": " | ".join(warnings),
                "error": "",
            })
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            print(f"ERROR ({message})")
            reports.append({"doc_id": doc_id, "title": row.get("title", ""), "status": "ERROR", "source_file": str(source_path), "text_chars": "0", "block_count": "0", "warnings": "", "error": message})

    write_jsonl(output_jsonl, documents)
    write_report(report_csv, reports)
    parsed_count = sum(1 for row in reports if row["status"].startswith("PARSED"))
    failed_count = len(reports) - parsed_count
    print(f"\nParse result: {parsed_count}/{len(rows)} sources parsed; {failed_count} missing/error.")
    print(f"Documents: {output_jsonl}")
    print(f"Report:    {report_csv}")
    if not documents:
        return 1
    return 0 if failed_count == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Parse PDF/HTML emergency-care sources into JSONL documents.")
    parser.add_argument("--catalog", type=Path, default=CATALOG_PATH)
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR)
    parser.add_argument("--output", type=Path, default=OUTPUT_JSONL)
    parser.add_argument("--report", type=Path, default=REPORT_CSV)
    args = parser.parse_args()
    return run(args.catalog, args.raw_dir, args.output, args.report)


if __name__ == "__main__":
    raise SystemExit(main())
