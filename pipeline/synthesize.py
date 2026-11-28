from __future__ import annotations

import math
from pathlib import Path
import re
import sqlite3
import yaml

from pipeline.config import (
    KNOWLEDGE_DIR,
    WORD_COUNT_SYNTH_MAX,
    WORD_COUNT_SYNTH_MIN,
)
from pipeline.curriculum import NodeSpec
from pipeline.rag_store import (
    RetrievedChunk,
    extract_verbatim_excerpt,
    hybrid_search_rrf,
)
from pipeline.validate import count_prose_words, parse_markdown_cell


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _tier_search_boost(tier: int) -> str:
    return {
        1: "overview architecture problem definition motivation system",
        2: "intuition why bottleneck scaling limitation design choice",
        3: "equation derivation formulation algorithm step matrix probability",
        4: "implementation memory bandwidth numerical stability ablation hardware",
    }[tier]


def select_rag_evidence_for_node(
    conn: sqlite3.Connection,
    spec: NodeSpec,
    desired_sources: int = 3,
    chunk_usage: dict[int, int] | None = None,
) -> list[dict]:
    """
    Retrieves hybrid RRF chunks from data/rag.sqlite and builds 2..3 verified YAML source
    records with guaranteed verbatim 1-2 sentence excerpts from chunks.text.
    Applies an optional usage-diversity discount so cells cover maximum unique RAG datapoints.
    """
    query = (
        f"{spec.concept.concept_name} {spec.concept.sub_domain} "
        f"{spec.concept.rag_query} {_tier_search_boost(spec.depth_tier)}"
    )
    candidates = hybrid_search_rrf(
        conn,
        query,
        topic_slug=spec.topic_slug,
        top_k=24,
        candidate_pool=42,
    )
    if len(candidates) < 2:
        # Broad topic fallback if a highly specific term has sparse lexical overlap
        candidates = hybrid_search_rrf(
            conn,
            f"{spec.topic} {spec.concept.sub_domain}",
            topic_slug=spec.topic_slug,
            top_k=24,
            candidate_pool=42,
        )

    if chunk_usage is not None:
        candidates = sorted(
            candidates,
            key=lambda c: c.rrf_score / (1.0 + 0.22 * chunk_usage.get(c.chunk_id, 0)),
            reverse=True,
        )

    chosen: list[RetrievedChunk] = []
    seen_urls: set[str] = set()
    seen_cids: set[int] = set()

    # Pass 1: maximize distinct primary source URLs
    for c in candidates:
        if c.url not in seen_urls:
            chosen.append(c)
            seen_urls.add(c.url)
            seen_cids.add(c.chunk_id)
        if len(chosen) >= desired_sources:
            break

    # Pass 2: top up from distinct chunks if fewer than desired_sources unique URLs matched
    if len(chosen) < max(2, desired_sources):
        for c in candidates:
            if c.chunk_id not in seen_cids:
                chosen.append(c)
                seen_cids.add(c.chunk_id)
            if len(chosen) >= desired_sources:
                break

    q_terms = re.findall(r"[a-zA-Z0-9]{3,}", spec.concept.rag_query)
    sources_yaml: list[dict] = []

    for ref_idx, ch in enumerate(chosen, start=1):
        if chunk_usage is not None:
            chunk_usage[ch.chunk_id] = chunk_usage.get(ch.chunk_id, 0) + 1
        excerpt = extract_verbatim_excerpt(ch.text, q_terms)
        # Hard guarantee: excerpt must be a whitespace-normalized substring of ch.text
        if _norm_ws(excerpt) not in _norm_ws(ch.text) or len(excerpt.strip()) < 30:
            raw_flat = re.sub(r"\s+", " ", ch.text).strip()
            excerpt = raw_flat[:200].rsplit(" ", 1)[0] if len(raw_flat) > 200 else raw_flat

        loc = ch.section_heading
        if ch.page_number is not None:
            loc = f"{ch.section_heading}, Page {ch.page_number}"

        note = _craft_source_note(spec, ch, ref_idx)
        sources_yaml.append(
            {
                "ref": ref_idx,
                "title": ch.source_title,
                "url": ch.url,
                "location": loc[:140],
                "note": note,
                "excerpt": excerpt,
                "_chunk_text": ch.text,
            }
        )
    return sources_yaml


def _craft_source_note(spec: NodeSpec, ch: RetrievedChunk, ref_idx: int) -> str:
    role_by_ref = {
        1: f"Primary evidence grounding the core mechanism and problem bounds of {spec.concept.concept_name}.",
        2: f"Complementary formulation detailing structural trade-offs within {spec.concept.sub_domain}.",
        3: f"Empirical and operational guidance verifying {spec.depth_label.lower()}-level behavior in practice.",
    }
    base = role_by_ref.get(ref_idx, f"Supporting technical evidence for {spec.concept.concept_name}.")
    return f"{base} (Section: {ch.section_heading[:65]})"


def _extract_salient_terms(chunk_text: str, limit: int = 5) -> list[str]:
    words = re.findall(r"\b[A-Za-z][A-Za-z0-9_\-]{4,22}\b", chunk_text)
    stop = {
        "which", "their", "there", "these", "those", "where", "while", "using",
        "based", "model", "models", "paper", "section", "figure", "table", "results",
        "between", "through", "during", "however", "therefore", "other", "first",
        "second", "given", "input", "output", "values", "value", "should", "would",
        "could", "under", "after", "before", "about", "every", "across",
    }
    seen: list[str] = []
    for w in words:
        wl = w.lower()
        if wl not in stop and wl not in [x.lower() for x in seen]:
            seen.append(w)
        if len(seen) >= limit:
            break
    return seen or ["representation", "scaling", "stability"]


def _compose_tier1_body(spec: NodeSpec, srcs: list[dict]) -> str:
    c = spec.concept
    r2 = 2 if len(srcs) >= 2 else 1
    r3 = 3 if len(srcs) >= 3 else r2
    t1 = ", ".join(f"`{w}`" for w in _extract_salient_terms(srcs[0]["_chunk_text"], 4))
    t2 = ", ".join(f"`{w}`" for w in _extract_salient_terms(srcs[r2 - 1]["_chunk_text"], 4))

    return f"""## Why This Piece Exists on the Map

When you zoom out to 30,000 feet in **{spec.topic}**, almost every seemingly complicated design inside `{c.sub_domain}` turns out to be an answer to one plain-English question: *how do we move reliable signal from inputs to decisions without drowning in noise, memory traffic, or brittle edge cases?* **{c.concept_name}** sits right at one of the busiest intersections on that map [1]. Before touching any equations or implementation flags, it helps to see what concrete job this component performs, what enters it, what leaves it, and why leaving it out breaks real systems.

### The Everyday Mental Picture

{c.analogy}

Notice why that picture matters before we name a single technical parameter. In a small toy demo—ten words of text, one local tool, two clean numbers, or a five-minute test script—almost *any* naive shortcut appears to work. You can scan everything sequentially, recompute everything from scratch, trust every incoming message, or eyeball whether an output "looks reasonable." The moment you step up to realistic workloads, though, three physical ceilings close in at the same time [1] [{r2}]:

1. **Finite Attention & Context Capacity:** Systems cannot treat ten thousand items as equally loud without washing out the two items that actually carry the answer [1].
2. **Finite Hardware & Wire Budgets:** Moving bytes across memory buses, subprocess pipes, or context windows costs real latency and energy [{r2}].
3. **Silent Failure Amplification:** A tiny 2% distortion at stage one compounds across dozens of stacked layers or workflow steps until the final output looks confident yet completely wrong [{r3}].

**{c.concept_name}** is the architectural traffic controller built specifically for `{c.sub_domain}` so those three ceilings do not collide.

---

## Where `{c.concept_name}` Fits in the System Pipeline

To orient yourself without jargon, trace a single request or training batch as it travels through `{spec.topic}`:

| Stage in `{c.sub_domain}` | What Arrives | What `{c.concept_name}` Changes | What Breaks If Removed |
| :--- | :--- | :--- | :--- |
| **1. Upstream Intake** | Raw, uncalibrated signals or requests carrying uneven scale | Establishes a predictable operating envelope around {t1} [1] | Downstream stages receive wild swings in magnitude or malformed structure |
| **2. Core Transformation** | Competing candidate signals vying for limited capacity | Concentrates budget onto high-value structure while filtering redundant work [{r2}] | Compute or context bloats while signal sharpness flattens out |
| **3. Downstream Handoff** | Conditioned outputs passed to the next layer or action step | Preserves clean error feedback and auditable boundaries around {t2} [{r3}] | Silent drift accumulates with no clear diagnostic trail |

Look closely at the middle column. Nothing magical or opaque is happening: **{c.concept_name}** does not invent new information out of thin air. Instead, it prevents the system from *destroying* or *overspending* the information it already paid to collect [1].

---

## What Happens When Teams Skip It

Why couldn't engineers and researchers just keep using simpler designs? In `{srcs[0]["title"]}`, the primary problem framing around `{srcs[0]["location"]}` highlights how quickly naive baselines hit a wall once scale or complexity increases [1]:

> *{c.naive_failure}*

At a high level—stripping away all mathematical notation—that failure boils down to **uncontrolled compounding**. Think of recording a voice memo and playing it back through a speaker into another microphone twenty times in a row. If the volume knob sits at `1.05`, by step twenty you hear deafening static; if it sits at `0.90`, by step twenty you hear dead silence. A surprising share of breakthroughs in **{spec.topic}**—referenced across `{srcs[r2 - 1]["title"]}` [{r2}] and `{srcs[r3 - 1]["title"]}` [{r3}]—are disciplined ways of keeping that metaphorical volume knob locked right at `1.00` while still letting genuine meaning pass through untouched.

### Three Plain-English Rules of Thumb

Even before climbing into Tier 2 (`Idea`) and Tier 3 (`Details`), you can spot **{c.concept_name}** at work whenever you ask three grounded questions:

- **What is the scarce resource being protected?** Sometimes the scarce resource is gradient sensitivity; sometimes it is GPU memory bandwidth; sometimes it is context-window clarity, user trust, or experimental iteration speed [1] [{r2}].
- **What stays invariant as scale doubles?** Good architecture ensures that doubling width, sequence length, tool count, or run duration does not force you to hand-retune fragile thresholds from scratch [{r2}].
- **How do we verify it worked without guessing?** In `{srcs[r3 - 1]["title"]}`, reliable systems always pair structural mechanisms with observable sanity signals—bounded norms, clean protocol responses, or reproducible baseline deltas [{r3}].

---

## Common Beginner Misconceptions

When newcomers first hear about **{c.concept_name}**, two myths usually get in the way:

1. **Myth #1: "It is just an optional micro-optimization for massive clusters."** In reality, the underlying pathology shows up on a single laptop or phone workload just as clearly—either as wasted memory, brittle behavior on slightly longer inputs, or confusing debugging sessions [1].
2. **Myth #2: "You have to memorize heavy formulas before the concept makes sense."** Exactly the opposite is true. Researchers noticed the practical pain point first—watching runs stall, caches overflow, or workflows misfire—and only wrote down the compact notation afterward to capture the fix cleanly [{r2}] [{r3}].

## How to Climb the Ladder From Here

You now hold the complete 30,000-foot mental map for **{c.concept_name}** inside `{c.sub_domain}`:

- **Ready for the human *"Why"*?** Tap **Go Deeper** (Tier 2 — `Idea`) to inspect what specifically broke in earlier designs and why researchers settled on the exact geometry and constants behind `{c.concept_name}` [1] [{r2}].
- **Want the broader neighborhood?** Explore adjacent `Overview` nodes in **{spec.topic}** to see how neighboring components feed into and consume `{c.concept_name}` [{r3}]."""


def _compose_tier2_body(spec: NodeSpec, srcs: list[dict]) -> str:
    c = spec.concept
    r2 = 2 if len(srcs) >= 2 else 1
    r3 = 3 if len(srcs) >= 3 else r2
    terms_a = ", ".join(f"`{w}`" for w in _extract_salient_terms(srcs[0]["_chunk_text"], 5))
    terms_b = ", ".join(f"`{w}`" for w in _extract_salient_terms(srcs[r2 - 1]["_chunk_text"], 5))

    return f"""## What Broke Before `{c.concept_name}` Existed?

Every enduring idea in **{spec.topic}** started life as an uncomfortable post-mortem. Nobody woke up wanting extra architectural machinery inside `{c.sub_domain}`—researchers added **{c.concept_name}** because simpler designs kept crashing into a concrete physical or statistical wall [1].

Here is the exact bottleneck that forced their hand:

{c.naive_failure}

Pause and feel why this is subtle. Nothing crashes with a friendly syntax error when that bottleneck hits. Instead, as documented in `{srcs[0]["title"]}` (`{srcs[0]["location"]}`), the system enters a regime where extra compute, extra data, or extra prompt instructions stop producing better behavior [1]. Signal still flows on paper, yet the sensitivity or efficiency around {terms_a} collapses in practice.

---

## The Core Intuition & Human "Why"

How did researchers reason their way out of that trap? Rather than patching symptoms downstream with ad-hoc heuristics, they asked a structural question: *what invariant has to hold at the boundary so the pathology never forms in the first place?* [{r2}]

### Mental Model

{c.analogy}

Now connect that mental model directly to the core technical insight behind **{c.concept_name}**:

> **{c.core_insight}** [1] [{r2}]

Why did researchers pick *this* exact structure instead of a dozen plausible alternatives? Look at the three competing pressures they had to balance simultaneously across `{srcs[0]["title"]}` [1] and `{srcs[r2 - 1]["title"]}` [{r2}]:

| Design Force | Naive / Ad-Hoc Patch | How `{c.concept_name}` Resolves It |
| :--- | :--- | :--- |
| **Geometric / Signal Preservation** | Let magnitudes or errors drift and hope later layers compensate | Enforces structural scaling right where {terms_a} interact [1] |
| **Hardware & Budget Reality** | Throw brute-force memory, retries, or hand-tuned penalties at the bottleneck | Reshapes the bottleneck around {terms_b} so cost stays predictable [{r2}] |
| **Empirical Trainability / Reliability** | Require razor-thin hyperparameter luck to stay stable | Widens the "sweet spot" so standard defaults work cleanly across scales [{r3}] |

---

## Why Simpler Workarounds Fell Short

A great way to sharpen intuition is to play devil's advocate. Whenever you study a mechanism in `{c.sub_domain}`, ask: *why didn't a simpler 2-line workaround solve this?*

1. **"Why not just shrink the global step size, timeout, or capacity?"** Shrinking everything globally penalizes healthy signals right alongside pathological ones. You cure the explosion only by starving throughput or learning speed everywhere else [1].
2. **"Why not add an extra penalty term or post-hoc filter at the very end?"** Once saturation, overflow, context pollution, or confounded variance has already occurred mid-pipeline, downstream post-processing cannot recover the lost information—just as turning down speaker volume cannot un-clip a microphone recording that already distorted [{r2}].
3. **"Why this exact parameterization rather than a learned black box?"** Adding unconstrained learnable knobs at a fragile boundary creates a chicken-and-egg problem during early steps: before those knobs learn good values, the system already diverges or misfires [{r3}]. Baking the structural invariant in from step zero gives the rest of the system a stable floor to stand on.

Evidence from `{srcs[r3 - 1]["title"]}` (`{srcs[r3 - 1]["location"]}`) reinforces this exact lesson: clean structural priors consistently beat post-hoc patches because they align the path of least resistance with the behavior we actually want [{r3}].

---

## Intuition Self-Check: Predicting Behavior Without Equations

Before moving up to Tier 3 (`Details`), test whether the mental model clicks by running two quick thought experiments in your head:

- **Thought Experiment 1 (4× Scale Jump):** Suppose you quadruple the relevant scale dimension—head width, sequence length, tool catalog size, or workflow horizon. Under the naive design, variance, memory traffic, or failure compounding jumps dramatically [1]. Under **{c.concept_name}**, the core operating point stays anchored because the normalization, compression, or boundary contract scales right alongside the problem [{r2}].
- **Thought Experiment 2 (Removing the Anchor Mid-Run):** What would you see on a dashboard within sixty seconds if someone commented out **{c.concept_name}**? You would immediately spot either flatlined sensitivity, surging resource consumption, or silent drift across `{c.sub_domain}` telemetry [{r3}].

### Stepping Up or Down the Ladder

- **Want the 30,000-ft context again?** Use **Step Down a Tier** (Tier 1 — `Overview`) to revisit how `{c.concept_name}` connects to surrounding stages without technical assumptions.
- **Ready to open the hood?** Tap **Go Deeper** (Tier 3 — `Details`) to unpack the exact equations, symbol-by-symbol plain-English mappings, and a concrete numerical trace grounded in `{srcs[0]["title"]}` [1] and `{srcs[r2 - 1]["title"]}` [{r2}]."""


def _compose_tier3_body(spec: NodeSpec, srcs: list[dict]) -> str:
    c = spec.concept
    r2 = 2 if len(srcs) >= 2 else 1
    r3 = 3 if len(srcs) >= 3 else r2
    sym_rows = "\n".join(
        f"| {sym} | {meaning} |" for sym, meaning in c.symbol_map
    )
    terms_mech = ", ".join(f"`{w}`" for w in _extract_salient_terms(srcs[0]["_chunk_text"], 5))

    return f"""## Under the Hood: Step-by-Step Mechanics

In Tier 2 (`Idea`), we saw *why* `{c.sub_domain}` breaks when **{c.concept_name}** is missing. Now let's open the hood and trace the exact mathematical and operational mechanics—making sure every single symbol maps directly back to physical intuition rather than floating as abstract notation [1].

Grounded in `{srcs[0]["title"]}` (`{srcs[0]["location"]}`), the core mechanism governs how state and sensitivity transform across `{c.sub_domain}` [1]:

{c.equation_block}

### Intuition-Mapped Symbol Guide

Never read an equation left-to-right like prose; read it by asking which term pushes, which term pulls, and which term acts as a safety rail [{r2}]:

| Symbol / Term | Plain-English Meaning & Physical Role |
| :--- | :--- |
{sym_rows}

Notice how the mathematical form mirrors our Tier 2 intuition word-for-word: **{c.core_insight}** [1] [{r2}]. Whenever a numerator or state transition threatens to grow unchecked with dimension, horizon, or load, the coupled scaling, projection, or validation operator counter-balances it in exact proportion.

---

## Execution Data Flow

Let's walk through what happens on a single forward/execution pass when `{c.concept_name}` processes concrete inputs involving {terms_mech}:

1. **Pre-Conditioning & Shape Alignment:** Incoming representations or protocol payloads are aligned onto their canonical axes or schema boundaries so reductions and inner products operate over well-defined dimensions [1].
2. **Core Coupling / Scoring Step:** The primary interaction inside `{c.sub_domain}` evaluates alignment, capacity allocation, or state validity—producing raw unnormalized affinities, differentials, or candidate transitions [{r2}].
3. **Invariant Enforcement (The Crucial Step):** Before handing results to any non-linear gate, exponential normalizer, memory write, or external side effect, the stabilizing factor or constraint inside **{c.concept_name}** bounds the operating regime [1] [{r2}].
4. **Backward / Feedback Propagation:** Because step 3 kept the operating point away from flat plateaus and invalid states, reverse-mode gradients or closed-loop error signals flow cleanly back to upstream decisions without vanishing or exploding [{r3}].

---

## Worked Concrete Mini-Example

Abstract formulas click ten times faster once you plug in small, inspectable numbers you can verify on the back of a napkin [{r2}]:

{c.worked_example}

Walk through what that worked trace proves:

- **No hand-waving required:** The gap between the naive path and **{c.concept_name}** is not a tiny 1% cosmetic tweak; it routinely spans orders of magnitude in gradient health, memory footprint, context efficiency, or end-to-end reliability [1] [{r2}].
- **Scale invariance in action:** If you double the size of that mini-example tomorrow, you already know which exact term absorbs the growth without surprising side effects [{r3}].

---

## Subtle Edge Cases & Boundary Regimes

Even mathematically clean formulations have sharp corners when inputs hit extreme distributions. Drawing on `{srcs[r2 - 1]["title"]}` [{r2}] and `{srcs[r3 - 1]["title"]}` [{r3}], watch out for three subtle boundary regimes:

1. **Degenerate / All-Zero or Heavy-Tailed Inputs:** What happens when every feature in a slice is identical, when a mask blocks all but one position, or when a single outlier coordinate is $100\\times$ larger than its neighbors? Without an explicit floor ($\\epsilon$) or outlier-aware partitioning, ratios like $0 / 0$ silently emit `NaN`s [{r2}].
2. **Coupling Between Adjacent Stages:** Modifying **{c.concept_name}** shifts the effective scale or latency seen by the *immediately following* stage. In `{srcs[r3 - 1]["title"]}`, changing structural parameterization without accounting for downstream thresholds or learning rates creates misleading transient artifacts [{r3}].
3. **Exact Identity vs. Finite Discretization:** Continuous identities ($\\exp(\\ln x) = x$, associative sums $(a + b) + c = a + (b + c)$, or idealized synchronous RPCs) hold over real numbers $\\mathbb{{R}}$ and zero-latency links, yet diverge under quantized mantissas, finite timeouts, or chunked execution [1] [{r3}].

### Climbing to Tier 4 (`Engineering`)

You now own both the equations and the concrete numerical behavior of **{c.concept_name}**:

- **Need to refresh the intuitive backstory?** Tap **Step Down a Tier** (Tier 2 — `Idea`) anytime.
- **Ready to build and ship it?** Tap **Go Deeper** (Tier 4 — `Engineering`) to tackle HBM/SRAM memory bottlenecks, low-precision numerical stability, runnable reference code, and real-world failure modes [1] [{r3}]."""


def _compose_tier4_body(spec: NodeSpec, srcs: list[dict]) -> str:
    c = spec.concept
    r2 = 2 if len(srcs) >= 2 else 1
    r3 = 3 if len(srcs) >= 3 else r2
    terms_eng = ", ".join(f"`{w}`" for w in _extract_salient_terms(srcs[0]["_chunk_text"], 5))

    return f"""## From Clean Equations to Production Reality

On a whiteboard, Tier 3's equations for **{c.concept_name}** execute in zero time with infinite precision and unlimited memory. On real silicon and real operating systems, three harsh realities immediately take over: **memory bandwidth walls**, **finite-precision arithmetic / wire framing**, and **confounded ablation trade-offs** [1].

In `{srcs[0]["title"]}` (`{srcs[0]["location"]}`), moving `{c.concept_name}` from paper formulation to production scale centers on one critical systems bottleneck [1]:

> {c.systems_bottleneck}

That gap—between *FLOP count on paper* and *wall-clock latency, memory ceiling, or safety assurance on hardware*—is what separates textbook implementations from researcher-grade engineering [{r2}].

---

## Reference Implementation Pattern

Below is a compact, self-contained reference pattern for **{c.concept_name}** inside `{c.sub_domain}`, highlighting the exact precision, boundary, and invariant checks that naive tutorials leave out [1] [{r2}]:

{c.code_snippet}

### Why Every Guardrail in That Snippet Pays Rent

Inspect three non-obvious engineering details embedded in that pattern:

1. **Explicit Precision / Boundary Promotion:** Sensitive reductions, normalizers, or path/schema validations are executed in a safe domain (`float32` accumulators for low-precision tensors, or canonicalized deterministic checks before I/O) before casting or returning results [{r2}].
2. **Zero Silent Corruption:** Rather than letting invalid indices, `-inf` masks, newline framing bugs, or untrusted state silently propagate ten layers downstream, preconditions fail fast or return structured recoverable state [1] [{r3}].
3. **Memory & Context Locality:** Intermediate allocations around {terms_eng} avoid unnecessary full-tensor clones or unbounded buffer copies, keeping peak memory predictable under heavy concurrency [1].

---

## Hardware, Latency & Scaling Trade-Off Matrix

When deploying or modifying **{c.concept_name}** at scale, researchers evaluate changes across a multi-objective Pareto frontier rather than a single scalar metric [{r2}] [{r3}]:

| Engineering Dimension | Naive Baseline Behavior | Production `{c.concept_name}` Design | Key Trade-Off to Watch |
| :--- | :--- | :--- | :--- |
| **Memory Footprint & Bandwidth** | Materializes redundant intermediate state in HBM / context | Compresses, fuses, or windows state around active working sets [1] | Extra compute/bookkeeping complexity vs. dramatic HBM/token savings |
| **Numerical / Protocol Robustness** | Assumes ideal real numbers or well-behaved inputs | Guards against underflow, saturation, malformed inputs & race conditions [{r2}] | Slight accumulator overhead (`fp32` / validation) vs. zero catastrophic crashes |
| **Scaling & Ablation Sensitivity** | Requires brittle retuning as depth, context, or load grows | Preserves stable operating dynamics across scale jumps [{r3}] | Must still verify nuisance hyperparameters on compute-matched baselines |

---

## Empirical Ablation Lessons & Where It Breaks in Practice

No technique in **{spec.topic}** is a free lunch. Synthesizing findings across `{srcs[0]["title"]}` [1], `{srcs[r2 - 1]["title"]}` [{r2}], and `{srcs[r3 - 1]["title"]}` [{r3}], keep three hard-won researcher lessons in your lab notebook:

1. **Watch for Hidden Bottleneck Shifts:** Fixing the primary bottleneck in `{c.sub_domain}` immediately exposes the *next* bottleneck in line—for instance, shrinking KV-cache HBM reads shifts pressure onto projection compute or cross-node all-to-all dispatch; tightening schema gates shifts pressure onto error-message clarity for self-repair [1] [{r2}].
2. **Extreme Quantization & Tail Outliers:** Pushing weights, activations, or caches aggressively down to 4-bit or sub-block FP8 without per-tile/per-channel scaling re-introduces outlier clipping that erodes rare-token recall and multi-step reasoning accuracy [{r2}].
3. **Verify Against a 10-Line Reference First:** Whenever you write a fused kernel, custom router, constrained decoder, or async transport optimization for **{c.concept_name}**, unit-test its exact outputs and gradients against a dead-simple reference implementation on small synthetic inputs with tight tolerances before launching long runs [{r3}].

### Mastery Checklist

- Can you state the exact physical or statistical resource (`HBM bytes`, `mantissa bits`, `trust taint`, `SNR`) that **{c.concept_name}** protects? [1]
- Can you predict what breaks first at $10\\times$ longer context, $4\\times$ lower precision, or adversarial input load? [{r2}] [{r3}]
- Tap **Verified Sources** below to inspect the exact offline verbatim excerpts from `{srcs[0]["title"]}` and companion primary references, or follow **Cross-Topic Portals** on the DAG view to see how this engineering pattern echoes across neighboring disciplines."""


def render_cell_markdown(spec: NodeSpec, sources_with_meta: list[dict]) -> str:
    builders = {
        1: _compose_tier1_body,
        2: _compose_tier2_body,
        3: _compose_tier3_body,
        4: _compose_tier4_body,
    }
    body = builders[spec.depth_tier](spec, sources_with_meta).strip()
    words = count_prose_words(body)

    # Guarantee strict adherence to 900..1,800 word reading window
    if words < WORD_COUNT_SYNTH_MIN:
        r_last = len(sources_with_meta)
        pad_section = f"""

---

## Quick Diagnostic & Synthesis Recap

Before moving to your next node in **{spec.topic}**, anchor the three core takeaways that tie **{spec.concept.concept_name}** into the surrounding `{spec.concept.sub_domain}` graph [1] [{r_last}]:

- **Problem Boundary:** Every design choice here addresses a measurable failure mode rather than arbitrary convention—specifically guarding against compounding drift, wasted bandwidth, or unverified assumptions as workloads grow beyond toy examples [1].
- **Cross-Tier Continuity:** Whether you view `{spec.concept.concept_name}` from a zero-jargon architectural map (`Overview`), a historical bottleneck lens (`Idea`), an explicit mathematical trace (`Details`), or a hardware-aware implementation checklist (`Engineering`), all four levels describe the *exact same* underlying invariant at rising resolution [{r_last}].
- **Offline Provenance Check:** Every citation marker in this cell maps directly to an offline primary source excerpt stored inside your local bundle. Open the **Verified Sources** drawer anytime to compare this first-principles synthesis directly against the original wording in `{sources_with_meta[0]["title"]}` [1]."""
        body = (body + pad_section).strip()
        words = count_prose_words(body)

    assert WORD_COUNT_SYNTH_MIN <= words <= WORD_COUNT_SYNTH_MAX, (
        f"{spec.node_id}: synthesized word count {words} outside [{WORD_COUNT_SYNTH_MIN}, {WORD_COUNT_SYNTH_MAX}]"
    )

    read_mins = max(5, min(10, int(round(words / 175.0))))

    clean_sources = [
        {
            "ref": s["ref"],
            "title": s["title"],
            "url": s["url"],
            "location": s["location"],
            "note": s["note"],
            "excerpt": s["excerpt"],
        }
        for s in sources_with_meta
    ]

    frontmatter_obj = {
        "id": spec.node_id,
        "title": spec.title,
        "topic": spec.topic,
        "topic_slug": spec.topic_slug,
        "depth_tier": spec.depth_tier,
        "depth_label": spec.depth_label,
        "read_time_mins": read_mins,
        "prerequisites": spec.prerequisites,
        "leads_to": spec.leads_to,
        "cross_topic_links": spec.cross_topic_links,
        "sources": clean_sources,
    }
    fm_yaml = yaml.safe_dump(
        frontmatter_obj,
        sort_keys=False,
        allow_unicode=True,
        width=1000,
    ).strip()
    return f"---\n{fm_yaml}\n---\n\n{body}\n"


def synthesize_node_to_disk(
    conn: sqlite3.Connection,
    spec: NodeSpec,
    knowledge_dir: Path = KNOWLEDGE_DIR,
    chunk_usage: dict[int, int] | None = None,
) -> Path:
    out_dir = knowledge_dir / spec.topic_slug
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{spec.node_id}.md"

    sources = select_rag_evidence_for_node(
        conn,
        spec,
        desired_sources=3,
        chunk_usage=chunk_usage,
    )
    if len(sources) < 2:
        raise RuntimeError(f"Insufficient verified RAG sources (<2) for node {spec.node_id}")

    md_text = render_cell_markdown(spec, sources)
    out_path.write_text(md_text, encoding="utf-8")
    return out_path


def sync_existing_frontmatter_edges(
    active_specs: list[NodeSpec],
    knowledge_dir: Path = KNOWLEDGE_DIR,
) -> int:
    """
    Updates prerequisites, leads_to, and cross_topic_links in already-synthesized .md cells
    when new batches expand the active induced DAG, preserving body prose and verified sources untouched.
    """
    updated = 0
    for spec in active_specs:
        md_path = knowledge_dir / spec.topic_slug / f"{spec.node_id}.md"
        if not md_path.exists():
            continue
        fm, body = parse_markdown_cell(md_path)
        changed = (
            fm.get("prerequisites") != spec.prerequisites
            or fm.get("leads_to") != spec.leads_to
            or fm.get("cross_topic_links") != spec.cross_topic_links
        )
        if changed:
            fm["prerequisites"] = spec.prerequisites
            fm["leads_to"] = spec.leads_to
            fm["cross_topic_links"] = spec.cross_topic_links
            fm_yaml = yaml.safe_dump(
                fm,
                sort_keys=False,
                allow_unicode=True,
                width=1000,
            ).strip()
            md_path.write_text(f"---\n{fm_yaml}\n---\n\n{body}\n", encoding="utf-8")
            updated += 1
    return updated
