from __future__ import annotations

from pathlib import Path

from pipeline.export_pwa import build_offline_pwa


def test_offline_pwa_self_hosted_and_precached(tmp_path: Path) -> None:
    out_dir = tmp_path / "pwa_out"
    stats = build_offline_pwa(out_dir=out_dir)

    assert (out_dir / "index.html").exists()
    assert (out_dir / "manifest.webmanifest").exists()
    assert (out_dir / "sw.js").exists()
    assert (out_dir / "icons" / "icon-192.png").exists()
    assert (out_dir / "icons" / "icon-512.png").exists()
    assert (out_dir / "data" / "manifest.json").exists()
    assert (out_dir / "data" / "topic_llm-architecture.json").exists()
    assert stats["precached_file_count"] >= 30

    html = (out_dir / "index.html").read_text(encoding="utf-8")
    # Strict offline enforcement: zero external CDN scripts or stylesheets
    assert "cdn.jsdelivr.net" not in html
    assert "./vendor/katex.min.js" in html
    assert "./vendor/marked.min.js" in html

    sw = (out_dir / "sw.js").read_text(encoding="utf-8")
    assert "./data/topic_llm-architecture.json" in sw
    assert "./vendor/fonts/KaTeX_Main-Regular.woff2" in sw
