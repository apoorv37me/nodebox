# nodebox

**`nodebox`** is a 100% offline-first knowledge synthesis pipeline and Android reader monorepo:

1. **`pipeline/` — Open-Access Discovery, Quarantine, Empirical Sizing & Hybrid Local RAG:**
   - Audits candidate open-access papers, specifications, and textbooks across 5 technical topics (`llm-architecture`, `mcp-and-tooling`, `ml-math-intuition`, `autonomous-workflows`, `researcher-mindset`).
   - Quarantines paywalled, login-walled, CAPTCHA-gated, corrupt, or thin links into `data/blocked_sources.json`.
   - Parses verified PDFs (`pymupdf4llm`) and HTML/Markdown docs (`trafilatura`) into `data/rag.sqlite` indexed with `sqlite-vec` (`BAAI/bge-small-en-v1.5`, 384-d) + SQLite `FTS5` hybrid Reciprocal Rank Fusion (RRF).
   - **Empirical Corpus Sizer (`pipeline/sizer.py`):** Computes the natural, non-redundant required cell count per topic (`556` balanced cells across `139` core concepts) directly from 384-d semantic cluster diversity ($\cos < 0.83$), distinct document sections, and source token mass (`data/corpus_sizing_report.json`).
   - Synthesizes a 4-tier progressive Directed Acyclic Graph (`Overview -> Idea -> Details -> Engineering`) of 5–10 minute Markdown cells (`knowledge/<topic_slug>/<node_id>.md`) with offline verbatim RAG excerpts, validated via `networkx` (`pipeline/validate.py`).

2. **`android-app/` — Native Offline Kotlin + Jetpack Compose Reader:**
   - Bundles `knowledge/` inside APK assets and supports incremental SHA-256 local folder imports via Android Storage Access Framework (SAF).
   - Indexes cells into Room + SQLite `@Fts4` for instant offline search and filtering.
   - Renders interactive tier-banded Compose `Canvas` DAGs, cross-topic portals, Markwon `4.6.2` + `JLaTeXMath` offline equations (`$...$` and `$$...$$`), Light/Sepia/Dark/AMOLED themes, and an Offline Provenance Drawer.

## Quick Commands

```bash
# Run pipeline unit & integration tests
pipeline/.venv/bin/pytest pipeline/tests -v

# Validate knowledge DAG & regenerate topological/tier layout manifest
pipeline/.venv/bin/python pipeline/validate.py

# Run empirically balanced synthesis + validation + asset sync + APK build
pipeline/.venv/bin/python pipeline/run_pipeline.py --target-cells auto --batch-size 25

# Run Android unit tests & assemble debug APK
cd android-app && ./gradlew testDebugUnitTest assembleDebug
```
