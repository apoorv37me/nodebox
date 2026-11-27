from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import feedparser
import httpx

from pipeline.config import BLOCKED_SOURCES_PATH, CACHE_DIR, ensure_dirs
from pipeline.seeds import SeedCandidate

BLOCKED_DOMAINS: set[str] = {
    "ieeexplore.ieee.org",
    "medium.com",
    "towardsdatascience.com",
    "link.springer.com",
    "sciencedirect.com",
    "onlinelibrary.wiley.com",
    "nature.com",
    "science.org",
    "jstor.org",
    "scribd.com",
    "coursehero.com",
    "chegg.com",
}

LOGIN_PATH_PATTERNS = (
    "/login",
    "/signin",
    "/sign-in",
    "/auth/",
    "/subscribe",
    "/paywall",
    "/account/login",
)

CAPTCHA_MARKERS = (
    "cf-chl-bypass",
    "challenges.cloudflare.com/turnstile",
    "g-recaptcha",
    "hcaptcha.com",
    "verify you are human",
    "<title>just a moment...</title>",
    "attention required! | cloudflare",
)

PAYWALL_PHRASES = (
    "purchase pdf",
    "institutional login",
    "access through your institution",
    "subscribe to read",
    "member-only story",
    "buy this article",
    "sign in to access",
)

USER_AGENT = "nodebox-open-rag/0.1 (offline-educational-corpus; +https://arxiv.org)"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_blocked_sources(path: Path = BLOCKED_SOURCES_PATH) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def save_blocked_sources(entries: list[dict], path: Path = BLOCKED_SOURCES_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Deduplicate by URL preserving earliest detection or latest reason
    by_url: dict[str, dict] = {}
    for item in entries:
        by_url[item["url"]] = item
    sorted_items = sorted(by_url.values(), key=lambda x: (x["domain"], x["url"]))
    path.write_text(json.dumps(sorted_items, indent=2) + "\n", encoding="utf-8")


def is_url_blocked(url: str, blocked_entries: list[dict]) -> tuple[bool, str | None]:
    parsed = urlparse(url)
    domain = parsed.netloc.lower().removeprefix("www.")
    for d in BLOCKED_DOMAINS:
        if domain == d or domain.endswith("." + d):
            return True, f"blocked_domain_policy:{d}"
    blocked_urls = {entry["url"] for entry in blocked_entries}
    if url in blocked_urls:
        return True, "previously_quarantined_url"
    return False, None


def inspect_response_payload(
    *,
    url: str,
    final_url: str,
    status_code: int,
    content_type: str,
    raw_bytes: bytes,
    expect_pdf: bool,
) -> tuple[bool, str | None]:
    """Pure validator over an HTTP response to quarantine paywalls, CAPTCHAs, errors, or corrupt binaries."""
    if status_code == 402:
        return False, "http_402_payment_required"
    if status_code in (401, 403):
        return False, f"http_{status_code}_access_denied_or_paywall"
    if status_code >= 400:
        return False, f"http_error_{status_code}"

    final_parsed = urlparse(final_url)
    final_path = final_parsed.path.lower()
    if any(pat in final_path for pat in LOGIN_PATH_PATTERNS):
        return False, "login_or_paywall_redirect"

    final_domain = final_parsed.netloc.lower().removeprefix("www.")
    for d in BLOCKED_DOMAINS:
        if final_domain == d or final_domain.endswith("." + d):
            return False, f"redirected_to_blocked_domain:{d}"

    if len(raw_bytes) < 256:
        return False, "corrupt_or_empty_payload"

    if expect_pdf:
        # Valid PDFs start with %PDF- within the first 1024 bytes
        if b"%PDF-" not in raw_bytes[:1024]:
            sample = raw_bytes[:4096].decode("utf-8", errors="ignore").lower()
            if any(m in sample for m in CAPTCHA_MARKERS):
                return False, "captcha_or_bot_challenge_instead_of_pdf"
            return False, "corrupt_pdf_or_html_interstitial"
        return True, None

    # Text / HTML / Markdown / RST inspection
    text_lower = raw_bytes[:32768].decode("utf-8", errors="ignore").lower()
    for marker in CAPTCHA_MARKERS:
        if marker in text_lower:
            return False, f"captcha_or_bot_challenge:{marker}"

    # Only flag paywall phrases when combined with thin article prose or explicit gate
    words = re.findall(r"[a-zA-Z]{3,}", text_lower)
    for phrase in PAYWALL_PHRASES:
        if phrase in text_lower and len(words) < 900:
            return False, f"paywall_interstitial:{phrase}"

    if len(words) < 120:
        return False, "low_signal_thin_content"

    return True, None


def verify_arxiv_metadata(arxiv_ids: list[str], client: httpx.Client) -> dict[str, dict]:
    """Query official export.arxiv.org API to verify open-access metadata."""
    if not arxiv_ids:
        return {}
    clean_ids = [aid.removeprefix("arxiv-").replace("-", ".", 1) for aid in arxiv_ids]
    query_url = f"https://export.arxiv.org/api/query?id_list={','.join(clean_ids)}&max_results={len(clean_ids)}"
    verified: dict[str, dict] = {}
    try:
        resp = client.get(query_url, timeout=25.0)
        if resp.status_code == 200:
            feed = feedparser.parse(resp.text)
            for entry in feed.entries:
                raw_id = entry.get("id", "").split("/abs/")[-1]
                base_id = re.sub(r"v\d+$", "", raw_id)
                verified[base_id] = {
                    "title": re.sub(r"\s+", " ", entry.get("title", "")).strip(),
                    "published": entry.get("published", ""),
                }
    except httpx.HTTPError:
        pass
    return verified


def discover_and_fetch_candidates(
    candidates: list[SeedCandidate],
    blocked_path: Path = BLOCKED_SOURCES_PATH,
    cache_dir: Path = CACHE_DIR,
) -> tuple[list[tuple[SeedCandidate, Path, str]], list[dict]]:
    """
    Inspects all seed candidates, skips/logs blocked sources into blocked_sources.json,
    caches verified open-access payloads on disk, and returns [(candidate, cached_file_path, sha256), ...].
    """
    ensure_dirs()
    cache_dir.mkdir(parents=True, exist_ok=True)
    blocked = load_blocked_sources(blocked_path)
    verified_results: list[tuple[SeedCandidate, Path, str]] = []

    with httpx.Client(
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=httpx.Timeout(35.0, connect=12.0),
    ) as client:
        # Query official arXiv API batch metadata first
        arxiv_source_ids = [c.source_id for c in candidates if c.source_id.startswith("arxiv-")]
        _ = verify_arxiv_metadata(arxiv_source_ids, client)

        for cand in candidates:
            parsed = urlparse(cand.url)
            domain = parsed.netloc.lower().removeprefix("www.")

            already_blocked, policy_reason = is_url_blocked(cand.url, blocked)
            if already_blocked:
                if policy_reason != "previously_quarantined_url":
                    blocked.append(
                        {
                            "url": cand.url,
                            "canonical_url": cand.canonical_url,
                            "domain": domain,
                            "reason": policy_reason,
                            "http_status": None,
                            "timestamp": _now_iso(),
                        }
                    )
                continue

            ext = ".pdf" if cand.source_type in ("arxiv_pdf", "open_pdf") else ".txt"
            cached_path = cache_dir / f"{cand.source_id}{ext}"

            if cached_path.exists() and cached_path.stat().st_size > 256:
                raw_bytes = cached_path.read_bytes()
                ok, reason = inspect_response_payload(
                    url=cand.url,
                    final_url=cand.url,
                    status_code=200,
                    content_type="application/pdf" if ext == ".pdf" else "text/plain",
                    raw_bytes=raw_bytes,
                    expect_pdf=(ext == ".pdf"),
                )
                if ok:
                    digest = hashlib.sha256(raw_bytes).hexdigest()
                    verified_results.append((cand, cached_path, digest))
                    continue

            try:
                resp = client.get(cand.url)
                raw_bytes = resp.content
                ok, reason = inspect_response_payload(
                    url=cand.url,
                    final_url=str(resp.url),
                    status_code=resp.status_code,
                    content_type=resp.headers.get("content-type", ""),
                    raw_bytes=raw_bytes,
                    expect_pdf=(ext == ".pdf"),
                )
                if not ok:
                    blocked.append(
                        {
                            "url": cand.url,
                            "canonical_url": cand.canonical_url,
                            "domain": domain,
                            "reason": reason or "failed_inspection",
                            "http_status": resp.status_code,
                            "timestamp": _now_iso(),
                        }
                    )
                    continue

                cached_path.write_bytes(raw_bytes)
                digest = hashlib.sha256(raw_bytes).hexdigest()
                verified_results.append((cand, cached_path, digest))
            except httpx.HTTPError as exc:
                blocked.append(
                    {
                        "url": cand.url,
                        "canonical_url": cand.canonical_url,
                        "domain": domain,
                        "reason": f"network_or_tls_error:{type(exc).__name__}",
                        "http_status": None,
                        "timestamp": _now_iso(),
                    }
                )

    save_blocked_sources(blocked, blocked_path)
    return verified_results, load_blocked_sources(blocked_path)
