from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.config import (
    ANDROID_APP_DIR,
    ANDROID_ASSETS_KNOWLEDGE_DIR,
    GRAPH_MANIFEST_PATH,
    KNOWLEDGE_DIR,
    RAG_DB_PATH,
    REPO_ROOT,
    SYNTHESIS_CHECKPOINT_PATH,
    ensure_dirs,
)
from pipeline.curriculum import generate_ordered_curriculum
from pipeline.discover import discover_and_fetch_candidates
from pipeline.ingest import ingest_verified_sources
from pipeline.rag_store import connect_rag_db, index_raw_sources_into_rag
from pipeline.seeds import SEED_CANDIDATES
from pipeline.synthesize import sync_existing_frontmatter_edges, synthesize_node_to_disk
from pipeline.validate import validate_knowledge_corpus

_INTERRUPTED = False


def _handle_sig(signum, _frame) -> None:
    global _INTERRUPTED
    _INTERRUPTED = True
    print(f"\n[SIGNAL {signum}] Clean interrupt requested — will finish current batch, validate, sync & exit.", flush=True)


def save_checkpoint(completed_cells: int, target_cells: int, batch_size: int) -> None:
    SYNTHESIS_CHECKPOINT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "completed_cells": completed_cells,
        "target_cells": target_cells,
        "batch_size": batch_size,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    SYNTHESIS_CHECKPOINT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def sync_knowledge_to_android_assets(
    knowledge_dir: Path = KNOWLEDGE_DIR,
    assets_dir: Path = ANDROID_ASSETS_KNOWLEDGE_DIR,
) -> int:
    """Mirrors validated knowledge/ (.md cells + graph_manifest.json) into Android assets."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    expected_rel_paths: set[Path] = set()

    for src in knowledge_dir.rglob("*"):
        if src.is_file() and (src.suffix == ".md" or src.name == "graph_manifest.json"):
            rel = src.relative_to(knowledge_dir)
            expected_rel_paths.add(rel)
            dst = assets_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.read_bytes() != src.read_bytes():
                shutil.copy2(src, dst)
                copied += 1

    # Prune stale asset files if any
    for existing in list(assets_dir.rglob("*")):
        if existing.is_file():
            rel = existing.relative_to(assets_dir)
            if rel not in expected_rel_paths:
                existing.unlink()

    return copied


def git_commit_batch(message: str) -> None:
    subprocess.run(["git", "add", "knowledge", "data/synthesis_checkpoint.json"], cwd=REPO_ROOT, check=True)
    if (ANDROID_APP_DIR / "app" / "build.gradle.kts").exists() and ANDROID_ASSETS_KNOWLEDGE_DIR.exists():
        subprocess.run(
            ["git", "add", str(ANDROID_ASSETS_KNOWLEDGE_DIR.relative_to(REPO_ROOT))],
            cwd=REPO_ROOT,
            check=True,
        )
    diff_check = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=REPO_ROOT)
    if diff_check.returncode != 0:
        subprocess.run(["git", "commit", "-m", message], cwd=REPO_ROOT, check=True)
        print(f"[GIT] Committed: {message}", flush=True)


def rebuild_android_apk_if_present() -> Path | None:
    app_gradle = ANDROID_APP_DIR / "app" / "build.gradle.kts"
    gradlew = ANDROID_APP_DIR / "gradlew"
    if not (app_gradle.exists() and gradlew.exists()):
        return None
    print("[ANDROID] Rebuilding debug APK with latest bundled knowledge assets...", flush=True)
    env = os.environ.copy()
    if "JAVA_HOME" not in env and Path("/usr/libexec/java_home").exists():
        jh = subprocess.run(["/usr/libexec/java_home", "-v", "21"], capture_output=True, text=True)
        if jh.returncode == 0 and jh.stdout.strip():
            env["JAVA_HOME"] = jh.stdout.strip()
    sdk_default = Path.home() / "Library" / "Android" / "sdk"
    if sdk_default.exists():
        env.setdefault("ANDROID_HOME", str(sdk_default))
        env.setdefault("ANDROID_SDK_ROOT", str(sdk_default))
    subprocess.run(
        ["./gradlew", "assembleDebug", "--no-daemon"],
        cwd=ANDROID_APP_DIR,
        env=env,
        check=True,
    )
    apk_path = ANDROID_APP_DIR / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if apk_path.exists():
        size_mb = apk_path.stat().st_size / (1024 * 1024)
        print(f"[ANDROID] Built APK: {apk_path} ({size_mb:.2f} MB)", flush=True)
        return apk_path
    return None


def ensure_rag_populated() -> None:
    ensure_dirs()
    need_ingest = True
    if RAG_DB_PATH.exists():
        conn = connect_rag_db(RAG_DB_PATH)
        try:
            cnt = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
            if cnt >= 50:
                need_ingest = False
        except Exception:
            need_ingest = True
        finally:
            conn.close()

    if need_ingest:
        print("[STAGE: RAG] Running open-access seed discovery, quarantine check & ingestion...", flush=True)
        verified, blocked = discover_and_fetch_candidates(SEED_CANDIDATES)
        print(f"[STAGE: RAG] Verified {len(verified)} open sources; quarantined {len(blocked)} blocked URLs.", flush=True)
        manifest = ingest_verified_sources(verified)
        print(f"[STAGE: RAG] Parsed {len(manifest)} high-signal documents into data/raw/.", flush=True)
        stats = index_raw_sources_into_rag()
        print(f"[STAGE: RAG] Indexed RAG SQLite store: {stats}", flush=True)


def run_pipeline(
    *,
    target_cells: int,
    batch_size: int,
    commit_batches: bool = True,
    sync_assets: bool = True,
    build_apk: bool = True,
) -> int:
    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    ensure_rag_populated()

    # Count how many ordered curriculum cells already exist on disk
    all_target_specs = generate_ordered_curriculum(target_cells)
    existing_count = 0
    for spec in all_target_specs:
        p = KNOWLEDGE_DIR / spec.topic_slug / f"{spec.node_id}.md"
        if p.exists():
            existing_count += 1
        else:
            break

    print(
        f"[PIPELINE] Resuming from {existing_count}/{target_cells} cells (batch_size={batch_size})...",
        flush=True,
    )

    if existing_count >= target_cells:
        sync_existing_frontmatter_edges(all_target_specs, KNOWLEDGE_DIR)
        ok, errs, manifest = validate_knowledge_corpus()
        if not ok:
            for e in errs[:25]:
                print(f"  ! {e}", file=sys.stderr)
            return 1
        if sync_assets and (ANDROID_APP_DIR / "app").exists():
            sync_knowledge_to_android_assets()
        save_checkpoint(target_cells, target_cells, batch_size)
        if build_apk:
            rebuild_android_apk_if_present()
        print(f"[PIPELINE] Target of {target_cells} validated cells already satisfied.", flush=True)
        return 0

    conn = connect_rag_db(RAG_DB_PATH)
    cursor = existing_count

    try:
        while cursor < target_cells and not _INTERRUPTED:
            next_ceiling = min(cursor + batch_size, target_cells)
            # Generate induced curriculum subgraph strictly up to next_ceiling so zero dangling edges exist!
            induced_specs = generate_ordered_curriculum(next_ceiling)

            # Synthesize new cells in [cursor : next_ceiling]
            for idx in range(cursor, next_ceiling):
                spec = induced_specs[idx]
                synthesize_node_to_disk(conn, spec, KNOWLEDGE_DIR)

            # Update frontmatter edges of prior cells that now connect forward into this batch
            sync_existing_frontmatter_edges(induced_specs, KNOWLEDGE_DIR)

            # Validate entire corpus + regenerate knowledge/graph_manifest.json
            ok, errs, manifest = validate_knowledge_corpus()
            if not ok:
                print(f"[BATCH VALIDATION FAILED at {next_ceiling} cells]", file=sys.stderr)
                for e in errs[:30]:
                    print(f"  - {e}", file=sys.stderr)
                return 1

            added = next_ceiling - cursor
            cursor = next_ceiling
            save_checkpoint(cursor, target_cells, batch_size)

            if sync_assets and (ANDROID_APP_DIR / "app").exists():
                copied = sync_knowledge_to_android_assets()
                print(
                    f"[BATCH OK] {cursor}/{target_cells} cells validated ({manifest['total_edges']} edges); "
                    f"synced {copied} updated files to Android assets.",
                    flush=True,
                )
            else:
                print(
                    f"[BATCH OK] {cursor}/{target_cells} cells validated ({manifest['total_edges']} edges) -> {GRAPH_MANIFEST_PATH.name}",
                    flush=True,
                )

            if commit_batches:
                git_commit_batch(
                    f"chore(knowledge): synthesize & validate +{added} cells ({cursor}/{target_cells} total)"
                )
    finally:
        conn.close()

    if build_apk:
        rebuild_android_apk_if_present()

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Resumable nodebox RAG + DAG synthesis pipeline.")
    parser.add_argument("--target-cells", type=int, default=1000, help="Target total cells (1..1000)")
    parser.add_argument("--batch-size", type=int, default=25, help="Cells per checkpointed/validated batch")
    parser.add_argument("--no-commit", action="store_true", help="Skip automatic git commits per batch")
    parser.add_argument("--no-sync-assets", action="store_true", help="Skip syncing knowledge/ into Android assets")
    parser.add_argument("--skip-apk", action="store_true", help="Skip rebuilding Android APK at completion")
    args = parser.parse_args()

    return run_pipeline(
        target_cells=args.target_cells,
        batch_size=args.batch_size,
        commit_batches=not args.no_commit,
        sync_assets=not args.no_sync_assets,
        build_apk=not args.skip_apk,
    )


if __name__ == "__main__":
    raise SystemExit(main())
