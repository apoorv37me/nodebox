from __future__ import annotations

from pathlib import Path

from pipeline.discover import (
    inspect_response_payload,
    is_url_blocked,
    load_blocked_sources,
    save_blocked_sources,
)


def test_blocked_domain_policy() -> None:
    blocked, reason = is_url_blocked("https://ieeexplore.ieee.org/document/12345", [])
    assert blocked is True
    assert reason is not None and "blocked_domain_policy" in reason

    ok_open, _ = is_url_blocked("https://arxiv.org/pdf/1706.03762.pdf", [])
    assert ok_open is False


def test_quarantine_http_errors_and_paywalls() -> None:
    ok404, reason404 = inspect_response_payload(
        url="https://example.org/missing.pdf",
        final_url="https://example.org/missing.pdf",
        status_code=404,
        content_type="text/html",
        raw_bytes=b"Not found" * 50,
        expect_pdf=True,
    )
    assert ok404 is False
    assert reason404 == "http_error_404"

    ok402, reason402 = inspect_response_payload(
        url="https://example.org/paper",
        final_url="https://example.org/paper",
        status_code=402,
        content_type="text/html",
        raw_bytes=b"Payment required" * 50,
        expect_pdf=False,
    )
    assert ok402 is False
    assert reason402 == "http_402_payment_required"


def test_quarantine_captcha_and_corrupt_pdf() -> None:
    html_interstitial = b"<html><title>Just a moment...</title><div>cf-chl-bypass</div></html>" * 10
    ok_pdf, reason_pdf = inspect_response_payload(
        url="https://example.org/paper.pdf",
        final_url="https://example.org/paper.pdf",
        status_code=200,
        content_type="text/html",
        raw_bytes=html_interstitial,
        expect_pdf=True,
    )
    assert ok_pdf is False
    assert reason_pdf is not None and "captcha" in reason_pdf

    valid_pdf_bytes = b"%PDF-1.7\n" + (b"0 1 2 3 stream content " * 40)
    ok_valid, reason_valid = inspect_response_payload(
        url="https://arxiv.org/pdf/1706.03762.pdf",
        final_url="https://arxiv.org/pdf/1706.03762.pdf",
        status_code=200,
        content_type="application/pdf",
        raw_bytes=valid_pdf_bytes,
        expect_pdf=True,
    )
    assert ok_valid is True
    assert reason_valid is None


def test_blocked_sources_persistence_dedup(tmp_path: Path) -> None:
    bpath = tmp_path / "blocked_sources.json"
    entries = [
        {
            "url": "https://medium.com/post-1",
            "domain": "medium.com",
            "reason": "blocked_domain_policy:medium.com",
            "timestamp": "2026-01-01T00:00:00Z",
        },
        {
            "url": "https://medium.com/post-1",
            "domain": "medium.com",
            "reason": "blocked_domain_policy:medium.com",
            "timestamp": "2026-01-02T00:00:00Z",
        },
    ]
    save_blocked_sources(entries, bpath)
    reloaded = load_blocked_sources(bpath)
    assert len(reloaded) == 1
    already, reason = is_url_blocked("https://arxiv.org/custom-quarantined", [{"url": "https://arxiv.org/custom-quarantined", "domain": "arxiv.org"}])
    assert already is True
    assert reason == "previously_quarantined_url"
