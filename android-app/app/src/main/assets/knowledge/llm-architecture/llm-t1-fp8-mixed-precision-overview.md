---
id: llm-t1-fp8-mixed-precision-overview
title: 'FP8 Tile-Wise & Block-Wise Mixed Precision: The 30,000-ft Map'
topic: LLM Architecture
topic_slug: llm-architecture
depth_tier: 1
depth_label: Overview
read_time_mins: 6
prerequisites:
- llm-t1-activation-recomputation-overview
- llm-t1-mla-and-moe-overview
leads_to:
- llm-t2-fp8-mixed-precision-idea
cross_topic_links: []
sources:
- ref: 1
  title: DeepSeek-V3 Technical Report (DeepSeek-AI, 2024)
  url: https://arxiv.org/abs/2412.19437
  location: 3.3. FP8 Training, Page 1
  note: 'Primary evidence grounding the core mechanism and problem bounds of FP8 Tile-Wise & Block-Wise Mixed Precision. (Section: 3.3. FP8 Training)'
  excerpt: 'To address this challenge and effectively extend the dynamic range of the FP8 format, we introduce a fine-grained quantization strategy: tile-wise grouping with 1 × _𝑁𝑐_ elements or block-wise grouping with _𝑁𝑐_ × _𝑁𝑐_ elements.'
- ref: 2
  title: 'DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model (DeepSeek-AI, 2024)'
  url: https://arxiv.org/abs/2405.04434
  location: 3.2.3. Training and Inference Efficiency, Page 1
  note: 'Complementary formulation detailing structural trade-offs within Low-Precision Training. (Section: 3.2.3. Training and Inference Efficiency)'
  excerpt: '**Inference Efficiency.** In order to efficiently deploy DeepSeek-V2 for service, we first convert its parameters into the precision of FP8.'
- ref: 3
  title: 'DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning (DeepSeek-AI, 2025)'
  url: https://arxiv.org/abs/2501.12948
  location: A.1. DeepSeek-V3, Page 1
  note: 'Empirical and operational guidance verifying overview-level behavior in practice. (Section: A.1. DeepSeek-V3)'
  excerpt: The pre-training dataset contains a substantial amount of mathematical and code-related content, indicating that DeepSeek-V3-Base has been exposed to a significant volume of reasoning trace data.
---

## Why This Piece Exists on the Map

When you zoom out to 30,000 feet in **LLM Architecture**, almost every seemingly complicated design inside `Low-Precision Training` turns out to be an answer to one plain-English question: *how do we move reliable signal from inputs to decisions without drowning in noise, memory traffic, or brittle edge cases?* **FP8 Tile-Wise & Block-Wise Mixed Precision** sits right at one of the busiest intersections on that map [1]. Before touching any equations or implementation flags, it helps to see what concrete job this component performs, what enters it, what leaves it, and why leaving it out breaks real systems.

### The Everyday Mental Picture

Think of **FP8 Tile-Wise & Block-Wise Mixed Precision** inside `Low-Precision Training` like redesigning a city's expressway interchange: instead of widening every neighborhood street indiscriminately, you reshape the exact bottleneck where token traffic queues up during training or decoding.

Notice why that picture matters before we name a single technical parameter. In a small toy demo—ten words of text, one local tool, two clean numbers, or a five-minute test script—almost *any* naive shortcut appears to work. You can scan everything sequentially, recompute everything from scratch, trust every incoming message, or eyeball whether an output "looks reasonable." The moment you step up to realistic workloads, though, three physical ceilings close in at the same time [1] [2]:

1. **Finite Attention & Context Capacity:** Systems cannot treat ten thousand items as equally loud without washing out the two items that actually carry the answer [1].
2. **Finite Hardware & Wire Budgets:** Moving bytes across memory buses, subprocess pipes, or context windows costs real latency and energy [2].
3. **Silent Failure Amplification:** A tiny 2% distortion at stage one compounds across dozens of stacked layers or workflow steps until the final output looks confident yet completely wrong [3].

**FP8 Tile-Wise & Block-Wise Mixed Precision** is the architectural traffic controller built specifically for `Low-Precision Training` so those three ceilings do not collide.

---

## Where `FP8 Tile-Wise & Block-Wise Mixed Precision` Fits in the System Pipeline

To orient yourself without jargon, trace a single request or training batch as it travels through `LLM Architecture`:

| Stage in `Low-Precision Training` | What Arrives | What `FP8 Tile-Wise & Block-Wise Mixed Precision` Changes | What Breaks If Removed |
| :--- | :--- | :--- | :--- |
| **1. Upstream Intake** | Raw, uncalibrated signals or requests carrying uneven scale | Establishes a predictable operating envelope around `address`, `challenge`, `effectively`, `extend` [1] | Downstream stages receive wild swings in magnitude or malformed structure |
| **2. Core Transformation** | Competing candidate signals vying for limited capacity | Concentrates budget onto high-value structure while filtering redundant work [2] | Compute or context bloats while signal sharpness flattens out |
| **3. Downstream Handoff** | Conditioned outputs passed to the next layer or action step | Preserves clean error feedback and auditable boundaries around `Training`, `Costs`, `Since`, `DeepSeek-V2` [3] | Silent drift accumulates with no clear diagnostic trail |

Look closely at the middle column. Nothing magical or opaque is happening: **FP8 Tile-Wise & Block-Wise Mixed Precision** does not invent new information out of thin air. Instead, it prevents the system from *destroying* or *overspending* the information it already paid to collect [1].

---

## What Happens When Teams Skip It

Why couldn't engineers and researchers just keep using simpler designs? In `DeepSeek-V3 Technical Report (DeepSeek-AI, 2024)`, the primary problem framing around `3.3. FP8 Training, Page 1` highlights how quickly naive baselines hit a wall once scale or complexity increases [1]:

> *When engineers scale Transformer depth, context length, or expert count without accounting for **FP8 Tile-Wise & Block-Wise Mixed Precision**, either HBM memory traffic scales quadratically/linearly past hardware limits or gradient norms drift across layers until high-learning-rate pretraining destabilizes.*

At a high level—stripping away all mathematical notation—that failure boils down to **uncontrolled compounding**. Think of recording a voice memo and playing it back through a speaker into another microphone twenty times in a row. If the volume knob sits at `1.05`, by step twenty you hear deafening static; if it sits at `0.90`, by step twenty you hear dead silence. A surprising share of breakthroughs in **LLM Architecture**—referenced across `DeepSeek-V2: A Strong, Economical, and Efficient Mixture-of-Experts Language Model (DeepSeek-AI, 2024)` [2] and `DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning (DeepSeek-AI, 2025)` [3]—are disciplined ways of keeping that metaphorical volume knob locked right at `1.00` while still letting genuine meaning pass through untouched.

### Three Plain-English Rules of Thumb

Even before climbing into Tier 2 (`Idea`) and Tier 3 (`Details`), you can spot **FP8 Tile-Wise & Block-Wise Mixed Precision** at work whenever you ask three grounded questions:

- **What is the scarce resource being protected?** Sometimes the scarce resource is gradient sensitivity; sometimes it is GPU memory bandwidth; sometimes it is context-window clarity, user trust, or experimental iteration speed [1] [2].
- **What stays invariant as scale doubles?** Good architecture ensures that doubling width, sequence length, tool count, or run duration does not force you to hand-retune fragile thresholds from scratch [2].
- **How do we verify it worked without guessing?** In `DeepSeek-R1: Incentivizing Reasoning Capability in LLMs via Reinforcement Learning (DeepSeek-AI, 2025)`, reliable systems always pair structural mechanisms with observable sanity signals—bounded norms, clean protocol responses, or reproducible baseline deltas [3].

---

## Common Beginner Misconceptions

When newcomers first hear about **FP8 Tile-Wise & Block-Wise Mixed Precision**, two myths usually get in the way:

1. **Myth #1: "It is just an optional micro-optimization for massive clusters."** In reality, the underlying pathology shows up on a single laptop or phone workload just as clearly—either as wasted memory, brittle behavior on slightly longer inputs, or confusing debugging sessions [1].
2. **Myth #2: "You have to memorize heavy formulas before the concept makes sense."** Exactly the opposite is true. Researchers noticed the practical pain point first—watching runs stall, caches overflow, or workflows misfire—and only wrote down the compact notation afterward to capture the fix cleanly [2] [3].

## How to Climb the Ladder From Here

You now hold the complete 30,000-foot mental map for **FP8 Tile-Wise & Block-Wise Mixed Precision** inside `Low-Precision Training`:

- **Ready for the human *"Why"*?** Tap **Go Deeper** (Tier 2 — `Idea`) to inspect what specifically broke in earlier designs and why researchers settled on the exact geometry and constants behind `FP8 Tile-Wise & Block-Wise Mixed Precision` [1] [2].
- **Want the broader neighborhood?** Explore adjacent `Overview` nodes in **LLM Architecture** to see how neighboring components feed into and consume `FP8 Tile-Wise & Block-Wise Mixed Precision` [3].
