# FeatureBench (working name)

**Status**: design phase. Not yet implemented. This directory captures the design as it stands after extensive brainstorming with the user (Davide). All decisions here are tentative and revisable.

## What it is, in one sentence

A benchmark for evaluating language models on **adding new public APIs to existing codebases** — the case SWE-bench's Stage III filter explicitly excludes — using **runtime LLM-driven probes** (Tau-bench style) to grade behaviour rather than gold-test imitation.

## The gap it fills

SWE-bench measures *implementation given a maintainer's spec* (mostly bug fixes; ~50% of its "Feature"-tagged instances are pure line edits, see [`../feature_analysis/report.md`](../feature_analysis/report.md)). It says nothing about whether a model can **design an API** — naming, signature, decomposition, completeness. The 11 known Stage III leakage cases (instances dropped because tests reference symbols introduced by the gold solution) are *exactly* the population where API-design ability matters, and they're systematically excluded from existing benchmarks. Verified caught all 11.

User's framing for why this matters:

> *"Any sw project is composed of API design, and implementation. SWE-Bench focuses almost entirely on implementation and makes us all blind about the models ability to design and architect things competently — which also kinda shows. So, getting this right will create a truly influential benchmark."*

## Where it sits on a roadmap

The user's longer-term goal is a **software-factory benchmark** (multi-agent orchestration on full releases / projects). The path to get there has three problems to solve, intentionally laddered:

1. **Measure new-feature-addition** ← this benchmark
2. Anti-cheating for harnesses with internet access
3. Expand unit from PR → release / milestone

(2) and (3) cannot be tackled until (1) is solved, because (1) introduces the naming/architecture-divergence problem at small scale where it's easier to debug. So FeatureBench is the foundational rung. After this, the same machinery generalises upward.

## Navigation

| File | Contents |
|---|---|
| [`protocol.md`](protocol.md) | Eval protocol: agent submission, helper LLM, probe execution, scoring |
| [`probe_taxonomy.md`](probe_taxonomy.md) | Probe types (Tier 1/2/3, NL-unit-test vs QA-style), authoring discipline |
| [`worked_example.md`](worked_example.md) | Concrete walkthrough on `pydata__xarray-5365` (vector cross product) — the canonical example we keep returning to |
| [`rationale.md`](rationale.md) | Design history with rejected alternatives — important context for future Claudes |
| [`calibration_plan.md`](calibration_plan.md) | All sweeps required at paper-publication time (helper, judge panel, n-trials, pass^k) |
| [`open_questions.md`](open_questions.md) | Outstanding TBDs |

## Key decisions, in one place

| Decision | Choice | Status |
|---|---|---|
| Agent submission style | Single-shot, locked-in patch | Firm |
| Stage 2 / shim layer | **None** — runtime LLM client adapts to whatever the agent built | Firm |
| Eval mechanism | LLM helper drives probes against the agent's library; rule-based outcome check | Firm |
| Helper LLM | Pinned dated alias of Claude Sonnet 4.6 (specific version TBD via calibration) | Tentative |
| Probe types | Behavioural (Tier 1) + property-based (Tier 2) + adversarial (Tier 3); NL-unit-test (a) + QA end-to-end (b) | Firm |
| Judges for QA probes | Panel at publication time (3-5 frontier models); single picked judge for consumers | Firm |
| Trials per probe | **n=3** tentatively (Tau-bench's choice for `pass^1` estimation) | Tentative — sweep at publication |
| Headline metric | `pass^1` averaged from n trials, like Tau-bench | Tentative |
| Per-instance aggregation | TBD: strict (all probes pass) vs lenient (continuous) | Open |
| Population | Bootstrap from 11 known Stage III leakage cases + ~47 P5/P6 patterns; expand later | Tentative |
| Scope cap | Small features only at v0 (≤3 new public symbols, ≤200 lines of gold change) | Tentative |
| Spec-completeness gate | Yes (à la Verified rubric) — annotators or LLM-judge filter | Open mechanism |

## Cost (consumer side, with n=3)

- 100 instances × ~50 probes × n=3 × ~$0.05 helper = **~$750**
- 30% QA probes × 1 judge × n=3 × ~$0.05 = **~$225**
- **Per agent eval: ~$1k** (down from earlier $2.4k estimate when we were considering pass^k=8)

Publication-time panel cost: $10-30k one-time (separate from per-eval cost — see [`calibration_plan.md`](calibration_plan.md)).
