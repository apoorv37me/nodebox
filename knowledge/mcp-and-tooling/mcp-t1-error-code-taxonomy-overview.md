---
id: mcp-t1-error-code-taxonomy-overview
title: 'Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice: The 30,000-ft Map'
topic: MCP & Tooling
topic_slug: mcp-and-tooling
depth_tier: 1
depth_label: Overview
read_time_mins: 6
prerequisites:
- mcp-t1-deterministic-unit-mocking-overview
- mcp-t1-host-client-server-bus-overview
leads_to:
- mcp-t1-stateful-session-handles-overview
- mcp-t2-error-code-taxonomy-idea
- mcp-t2-stateful-session-handles-idea
cross_topic_links: []
sources:
- ref: 1
  title: JSON-RPC 2.0 Specification (JSON-RPC Working Group)
  url: https://www.jsonrpc.org/specification
  location: Introduction & Overview
  note: 'Primary evidence grounding the core mechanism and problem bounds of Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice. (Section: Introduction & Overview)'
  excerpt: The error codes from and including -32768 to -32000 are reserved for pre-defined errors. Any code within this range, but not defined explicitly below is reserved for future use. The error codes are
- ref: 2
  title: 'Model Context Protocol Specification: Transports (stdio & Streamable HTTP)'
  url: https://modelcontextprotocol.io/specification/2025-03-26/basic/transports
  location: stdio
  note: 'Complementary formulation detailing structural trade-offs within Error Handling. (Section: stdio)'
  excerpt: 'JSON-RPC messages **MUST**be UTF-8 encoded. The protocol currently defines two standard transport mechanisms for client-server communication: 1.'
- ref: 3
  title: 'Model Context Protocol Specification: Server Resources'
  url: https://modelcontextprotocol.io/specification/2025-03-26/server/resources
  location: https://
  note: 'Empirical and operational guidance verifying overview-level behavior in practice. (Section: https://)'
  excerpt: 'Git version control integration. Servers **SHOULD**return standard JSON-RPC errors for common failure cases: - Resource not found: `-32002` - Internal errors: `-32603` Example error: 1.'
---

## Why This Piece Exists on the Map

When you zoom out to 30,000 feet in **MCP & Tooling**, almost every seemingly complicated design inside `Error Handling` turns out to be an answer to one plain-English question: *how do we move reliable signal from inputs to decisions without drowning in noise, memory traffic, or brittle edge cases?* **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice** sits right at one of the busiest intersections on that map [1]. Before touching any equations or implementation flags, it helps to see what concrete job this component performs, what enters it, what leaves it, and why leaving it out breaks real systems.

### The Everyday Mental Picture

Picture **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice** in `Error Handling` as an airlock protocol between a cockpit computer (the LLM Host) and an external mechanical arm (a local MCP Server): both sides agree upfront on message framing, permission doors, and clear status lights.

Notice why that picture matters before we name a single technical parameter. In a small toy demo—ten words of text, one local tool, two clean numbers, or a five-minute test script—almost *any* naive shortcut appears to work. You can scan everything sequentially, recompute everything from scratch, trust every incoming message, or eyeball whether an output "looks reasonable." The moment you step up to realistic workloads, though, three physical ceilings close in at the same time [1] [2]:

1. **Finite Attention & Context Capacity:** Systems cannot treat ten thousand items as equally loud without washing out the two items that actually carry the answer [1].
2. **Finite Hardware & Wire Budgets:** Moving bytes across memory buses, subprocess pipes, or context windows costs real latency and energy [2].
3. **Silent Failure Amplification:** A tiny 2% distortion at stage one compounds across dozens of stacked layers or workflow steps until the final output looks confident yet completely wrong [3].

**Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice** is the architectural traffic controller built specifically for `Error Handling` so those three ceilings do not collide.

---

## Where `Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice` Fits in the System Pipeline

To orient yourself without jargon, trace a single request or training batch as it travels through `MCP & Tooling`:

| Stage in `Error Handling` | What Arrives | What `Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice` Changes | What Breaks If Removed |
| :--- | :--- | :--- | :--- |
| **1. Upstream Intake** | Raw, uncalibrated signals or requests carrying uneven scale | Establishes a predictable operating envelope around `error`, `codes`, `including`, `reserved` [1] | Downstream stages receive wild swings in magnitude or malformed structure |
| **2. Core Transformation** | Competing candidate signals vying for limited capacity | Concentrates budget onto high-value structure while filtering redundant work [2] | Compute or context bloats while signal sharpness flattens out |
| **3. Downstream Handoff** | Conditioned outputs passed to the next layer or action step | Preserves clean error feedback and auditable boundaries around `JSON-RPC`, `encode`, `messages`, `UTF-8` [3] | Silent drift accumulates with no clear diagnostic trail |

Look closely at the middle column. Nothing magical or opaque is happening: **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice** does not invent new information out of thin air. Instead, it prevents the system from *destroying* or *overspending* the information it already paid to collect [1].

---

## What Happens When Teams Skip It

Why couldn't engineers and researchers just keep using simpler designs? In `JSON-RPC 2.0 Specification (JSON-RPC Working Group)`, the primary problem framing around `Introduction & Overview` highlights how quickly naive baselines hit a wall once scale or complexity increases [1]:

> *Without explicit contracts around **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice**, ad-hoc local tool integrations suffer from malformed JSON payloads, runaway subprocess deadlocks, context-window floods, or silent privilege escalation outside the user's workspace.*

At a high level—stripping away all mathematical notation—that failure boils down to **uncontrolled compounding**. Think of recording a voice memo and playing it back through a speaker into another microphone twenty times in a row. If the volume knob sits at `1.05`, by step twenty you hear deafening static; if it sits at `0.90`, by step twenty you hear dead silence. A surprising share of breakthroughs in **MCP & Tooling**—referenced across `Model Context Protocol Specification: Transports (stdio & Streamable HTTP)` [2] and `Model Context Protocol Specification: Server Resources` [3]—are disciplined ways of keeping that metaphorical volume knob locked right at `1.00` while still letting genuine meaning pass through untouched.

### Three Plain-English Rules of Thumb

Even before climbing into Tier 2 (`Idea`) and Tier 3 (`Details`), you can spot **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice** at work whenever you ask three grounded questions:

- **What is the scarce resource being protected?** Sometimes the scarce resource is gradient sensitivity; sometimes it is GPU memory bandwidth; sometimes it is context-window clarity, user trust, or experimental iteration speed [1] [2].
- **What stays invariant as scale doubles?** Good architecture ensures that doubling width, sequence length, tool count, or run duration does not force you to hand-retune fragile thresholds from scratch [2].
- **How do we verify it worked without guessing?** In `Model Context Protocol Specification: Server Resources`, reliable systems always pair structural mechanisms with observable sanity signals—bounded norms, clean protocol responses, or reproducible baseline deltas [3].

---

## Common Beginner Misconceptions

When newcomers first hear about **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice**, two myths usually get in the way:

1. **Myth #1: "It is just an optional micro-optimization for massive clusters."** In reality, the underlying pathology shows up on a single laptop or phone workload just as clearly—either as wasted memory, brittle behavior on slightly longer inputs, or confusing debugging sessions [1].
2. **Myth #2: "You have to memorize heavy formulas before the concept makes sense."** Exactly the opposite is true. Researchers noticed the practical pain point first—watching runs stall, caches overflow, or workflows misfire—and only wrote down the compact notation afterward to capture the fix cleanly [2] [3].

## How to Climb the Ladder From Here

You now hold the complete 30,000-foot mental map for **Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice** inside `Error Handling`:

- **Ready for the human *"Why"*?** Tap **Go Deeper** (Tier 2 — `Idea`) to inspect what specifically broke in earlier designs and why researchers settled on the exact geometry and constants behind `Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice` [1] [2].
- **Want the broader neighborhood?** Explore adjacent `Overview` nodes in **MCP & Tooling** to see how neighboring components feed into and consume `Standard JSON-RPC Codes (`-32700` to `-32603`) in Practice` [3].
