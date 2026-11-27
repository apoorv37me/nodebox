from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_DIR = REPO_ROOT / "pipeline"
DATA_DIR = REPO_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
RAW_DIR = DATA_DIR / "raw"
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
ANDROID_APP_DIR = REPO_ROOT / "android-app"
ANDROID_ASSETS_KNOWLEDGE_DIR = (
    ANDROID_APP_DIR / "app" / "src" / "main" / "assets" / "knowledge"
)

BLOCKED_SOURCES_PATH = DATA_DIR / "blocked_sources.json"
SOURCES_MANIFEST_PATH = DATA_DIR / "sources_manifest.json"
SYNTHESIS_CHECKPOINT_PATH = DATA_DIR / "synthesis_checkpoint.json"
RAG_DB_PATH = DATA_DIR / "rag.sqlite"
GRAPH_MANIFEST_PATH = KNOWLEDGE_DIR / "graph_manifest.json"

EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBEDDING_DIM = 384

CHUNK_MIN_TOKENS = 380
CHUNK_TARGET_TOKENS = 480
CHUNK_MAX_TOKENS = 600
CHUNK_OVERLAP_TOKENS = 60

WORD_COUNT_SYNTH_MIN = 920
WORD_COUNT_SYNTH_MAX = 1750
WORD_COUNT_VALIDATOR_MIN = 700
WORD_COUNT_VALIDATOR_MAX = 1850

DEPTH_LABELS: dict[int, str] = {
    1: "Overview",
    2: "Idea",
    3: "Details",
    4: "Engineering",
}

TOPICS: dict[str, dict[str, str]] = {
    "llm-architecture": {
        "title": "LLM Architecture",
        "prefix": "llm",
        "subtitle": "Toy transformers, scaling laws, DeepSeek MLA/MoE, data decanting, and 32B post-training",
    },
    "mcp-and-tooling": {
        "title": "MCP & Tooling",
        "prefix": "mcp",
        "subtitle": "Model Context Protocol specs, JSON-RPC client/server design, and safe local tool interfaces",
    },
    "ml-math-intuition": {
        "title": "ML Math Intuition",
        "prefix": "math",
        "subtitle": "Motivation-first linear algebra, matrix calculus, information theory, and optimization stability",
    },
    "autonomous-workflows": {
        "title": "Autonomous Workflows",
        "prefix": "auto",
        "subtitle": "Event-driven agents, FSM structured outputs, OS-style memory tiers, and prompt-injection guardrails",
    },
    "researcher-mindset": {
        "title": "Researcher Mindset",
        "prefix": "res",
        "subtitle": "Empirical-first debugging, three-pass paper reading, toy ablations, and scaling hygiene",
    },
}


def ensure_dirs() -> None:
    for d in (DATA_DIR, CACHE_DIR, RAW_DIR, KNOWLEDGE_DIR):
        d.mkdir(parents=True, exist_ok=True)
    for slug in TOPICS:
        (KNOWLEDGE_DIR / slug).mkdir(parents=True, exist_ok=True)
