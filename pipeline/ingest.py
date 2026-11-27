from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pymupdf
import pymupdf4llm
import trafilatura

from pipeline.config import (
    BLOCKED_SOURCES_PATH,
    RAW_DIR,
    SOURCES_MANIFEST_PATH,
    ensure_dirs,
)
from pipeline.discover import load_blocked_sources, save_blocked_sources
from pipeline.seeds import SeedCandidate


def _clean_text(md: str) -> str:
    # Remove excessive blank lines, control chars, and broken ligature artifacts
    md = md.replace("\x00", "").replace("\ufffd", "")
    md = re.sub(r"\n{3,}", "\n\n", md)
    return md.strip()


def extract_pdf_pages(pdf_path: Path, start_page: int = 0, max_pages: int = 20) -> list[dict]:
    """Extract clean page-by-page Markdown using pymupdf4llm with exact 1-based page numbers."""
    doc = pymupdf.open(str(pdf_path))
    try:
        total = doc.page_count
        if total == 0:
            return []
        end_page = min(total, start_page + max_pages)
        selected_pages = list(range(start_page, end_page))
        chunks = pymupdf4llm.to_markdown(
            doc,
            pages=selected_pages,
            page_chunks=True,
            show_progress=False,
        )
        pages_out: list[dict] = []
        for item in chunks:
            meta = item.get("metadata", {})
            page_no = int(meta.get("page", 1))
            text = _clean_text(item.get("text", ""))
            if len(text.split()) >= 20:
                pages_out.append({"page_number": page_no, "markdown": text})
        return pages_out
    finally:
        doc.close()


def extract_doc_or_html(raw_path: Path, url: str) -> list[dict]:
    """Extract clean Markdown from HTML via trafilatura, or directly clean raw Markdown/RST specs."""
    raw_text = raw_path.read_text(encoding="utf-8", errors="ignore")
    stripped = raw_text.lstrip()

    is_html = (
        stripped.lower().startswith("<!doctype html")
        or stripped.lower().startswith("<html")
        or "<body" in stripped[:4000].lower()
    )

    if is_html:
        extracted = trafilatura.extract(
            raw_text,
            url=url,
            output_format="markdown",
            include_tables=True,
            include_links=False,
            include_comments=False,
            favor_recall=True,
        )
        cleaned = _clean_text(extracted or "")
    else:
        # Raw GitHub Markdown or PyTorch RST documentation
        cleaned = _clean_text(raw_text)

    if len(cleaned.split()) < 150:
        return []
    return [{"page_number": None, "markdown": cleaned}]


def ingest_verified_sources(
    verified_items: list[tuple[SeedCandidate, Path, str]],
    raw_dir: Path = RAW_DIR,
    manifest_path: Path = SOURCES_MANIFEST_PATH,
    blocked_path: Path = BLOCKED_SOURCES_PATH,
) -> list[dict]:
    """
    Parses verified PDFs and HTML/Markdown specs into structured JSON files in data/raw/<source_id>.json.
    Quarantines any source whose extracted prose turns out to be empty/low-signal after parsing.
    """
    ensure_dirs()
    raw_dir.mkdir(parents=True, exist_ok=True)
    blocked = load_blocked_sources(blocked_path)
    manifest: list[dict] = []

    for cand, cached_file, sha256 in verified_items:
        out_json = raw_dir / f"{cand.source_id}.json"
        if out_json.exists():
            try:
                existing = json.loads(out_json.read_text(encoding="utf-8"))
                if existing.get("sha256") == sha256 and existing.get("pages"):
                    manifest.append(
                        {k: v for k, v in existing.items() if k != "pages"}
                    )
                    continue
            except json.JSONDecodeError:
                pass

        try:
            if cand.source_type in ("arxiv_pdf", "open_pdf"):
                pages = extract_pdf_pages(
                    cached_file,
                    start_page=cand.start_page,
                    max_pages=cand.max_pages,
                )
            else:
                pages = extract_doc_or_html(cached_file, cand.url)
        except Exception as exc:
            domain = urlparse(cand.url).netloc.lower().removeprefix("www.")
            blocked.append(
                {
                    "url": cand.url,
                    "canonical_url": cand.canonical_url,
                    "domain": domain,
                    "reason": f"parse_failure:{type(exc).__name__}",
                    "http_status": 200,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            continue

        total_words = sum(len(p["markdown"].split()) for p in pages)
        if not pages or total_words < 180:
            domain = urlparse(cand.url).netloc.lower().removeprefix("www.")
            blocked.append(
                {
                    "url": cand.url,
                    "canonical_url": cand.canonical_url,
                    "domain": domain,
                    "reason": f"post_parse_low_signal_words:{total_words}",
                    "http_status": 200,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )
            continue

        record = {
            "source_id": cand.source_id,
            "title": cand.title,
            "authors": cand.authors,
            "year": cand.year,
            "url": cand.canonical_url,
            "fetch_url": cand.url,
            "domain": urlparse(cand.canonical_url).netloc.lower().removeprefix("www."),
            "topic_slug": cand.topic_slug,
            "source_type": cand.source_type,
            "raw_path": str(out_json.relative_to(raw_dir.parent.parent)),
            "sha256": sha256,
            "word_count": total_words,
            "ingested_at": datetime.now(timezone.utc).isoformat(),
            "pages": pages,
        }
        out_json.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        manifest.append({k: v for k, v in record.items() if k != "pages"})

    save_blocked_sources(blocked, blocked_path)
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest
