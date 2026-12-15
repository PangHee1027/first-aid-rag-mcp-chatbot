#!/usr/bin/env python3
"""Download official external-source pages/documents listed in data/source_catalog.csv.

Run from the project root:
    python scripts/download_external_sources.py

Only URLs in the project source catalog are fetched. Failed downloads are logged;
this script does not claim a file was acquired unless it verifies the response.
"""
from __future__ import annotations

import argparse
import csv
import ssl
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data" / "source_catalog.csv"
OUTPUT_DIR = ROOT / "data" / "raw" / "external"
REPORT = OUTPUT_DIR / "download_report.csv"
USER_AGENT = "Mozilla/5.0 (compatible; EmergencyChatbotResearch/1.0; +https://www.kdca.go.kr/)"
TIMEOUT_SECONDS = 30


def _build_ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


_SSL_CONTEXT = _build_ssl_context()


def fetch(url: str) -> tuple[bytes, str, str]:
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,text/html,*/*"})
    with urlopen(request, timeout=TIMEOUT_SECONDS, context=_SSL_CONTEXT) as response:
        body = response.read()
        content_type = response.headers.get("Content-Type", "")
        final_url = response.geturl()
    return body, content_type, final_url


def classify_payload(body: bytes, content_type: str, preferred: str) -> str | None:
    head = body[:512].lstrip().lower()
    if body.startswith(b"%PDF-"):
        return ".pdf"
    if "html" in content_type.lower() or head.startswith(b"<!doctype html") or b"<html" in head:
        return ".html"
    # Some public-sector download endpoints return application/octet-stream.
    if preferred.lower() == "pdf" and body[:4] == b"%PDF":
        return ".pdf"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Download official external sources from source_catalog.csv")
    parser.add_argument("--skip-existing", action="store_true", help="Skip files that already exist locally")
    args = parser.parse_args()

    if not CATALOG.exists():
        print(f"[ERROR] Source catalog not found: {CATALOG}", file=sys.stderr)
        return 2

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with CATALOG.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    report_rows: list[dict[str, str]] = []
    for index, row in enumerate(rows, start=1):
        doc_id = row["doc_id"].strip()
        filename = row["filename"].strip()
        source_type = row["source_type"].strip().lower()
        source_url = row["source_url"].strip()
        download_url = row.get("download_url", "").strip()

        existing_path = OUTPUT_DIR / filename
        if args.skip_existing and existing_path.exists() and existing_path.stat().st_size > 0:
            rel = str(existing_path.relative_to(ROOT)).replace("\\", "/")
            report_rows.append(
                {
                    "doc_id": doc_id,
                    "title": row["title"].strip(),
                    "status": "DOWNLOADED",
                    "saved_files": rel,
                    "attempt_errors": "",
                    "checked_at_local": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
            print(f"[{index}/{len(rows)}] CACHED {doc_id}: {rel}")
            continue

        candidates: list[tuple[str, str]] = []
        if download_url:
            candidates.append((download_url, "direct_download"))
        candidates.append((source_url, "source_page"))

        saved: list[str] = []
        errors: list[str] = []
        status = "FAILED"
        for url, route in candidates:
            if not url:
                continue
            try:
                body, content_type, final_url = fetch(url)
                ext = classify_payload(body, content_type, source_type if route == "direct_download" else "html")
                if ext is None:
                    errors.append(f"{route}: unexpected response ({content_type or 'unknown content-type'}, {len(body)} bytes)")
                    continue

                if route == "source_page" and source_type == "pdf":
                    out_name = f"{doc_id}_landing_page.html"
                elif ext == ".pdf":
                    out_name = filename if filename.lower().endswith(".pdf") else f"{doc_id}{ext}"
                else:
                    out_name = filename if filename.lower().endswith(".html") else f"{doc_id}{ext}"

                out_path = OUTPUT_DIR / out_name
                out_path.write_bytes(body)
                saved.append(str(out_path.relative_to(ROOT)).replace("\\", "/"))
                status = "DOWNLOADED"
                # For HTML sources, source page is the target. For PDFs, stop on the PDF.
                if ext == ".pdf" or source_type == "html":
                    break
            except (HTTPError, URLError, TimeoutError, OSError) as exc:
                errors.append(f"{route}: {type(exc).__name__}: {exc}")
            time.sleep(0.5)

        if status == "DOWNLOADED":
            print(f"[{index}/{len(rows)}] OK  {doc_id}: {', '.join(saved)}")
        else:
            print(f"[{index}/{len(rows)}] FAIL {doc_id}: {' | '.join(errors) or 'no usable URL'}")

        report_rows.append({
            "doc_id": doc_id,
            "title": row.get("title", ""),
            "status": status,
            "saved_files": ";".join(saved),
            "attempt_errors": " | ".join(errors),
            "checked_at_local": time.strftime("%Y-%m-%d %H:%M:%S"),
        })

    with REPORT.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["doc_id", "title", "status", "saved_files", "attempt_errors", "checked_at_local"])
        writer.writeheader()
        writer.writerows(report_rows)

    ok_count = sum(item["status"] == "DOWNLOADED" for item in report_rows)
    print(f"\nResult: {ok_count}/{len(report_rows)} downloaded. Report: {REPORT}")
    print("Review the source license and the downloaded files before indexing them into RAG.")
    return 0 if ok_count == len(report_rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
