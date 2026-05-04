# Open questions

Things we discussed but didn't fully resolve. Listed here so future Claudes know what's still up for grabs.

## Per-instance score aggregation

**Question**: how do we go from per-probe pass rates to a per-instance score?

**Candidates** (from [`protocol.md`](protocol.md)):

- **Strict**: instance is *resolved* iff every probe has `probe_pass_rate == 1`. Matches SWE-bench's binary spirit. Likely produces low headline numbers.
- **Lenient**: per-instance score is `mean(probe_pass_rate across probes)`, ∈ [0, 1]. Continuous.
- **Weighted**: probes weighted by tier (Tier 1 strict, Tier 2 lenient threshold like ≥80%, Tier 3 bonus credit).

**Lean**: report both strict and lenient. Strict goes on the leaderboard; lenient is supplementary diagnostic. Weighted is overcomplicated for v0.

**Why open**: depends on how the empirical data looks. If most agents pass most Tier 1 probes but split on Tier 3, the lenient/strict gap will be informative. If everything bunches at the top or bottom, only one matters. Decide after first run.

## How much of the agent's source does the helper see?

**Candidates**:

- **Full source** — helper can `cat`, grep, read tests, read everything. Most discoverable, most cheating-surface (helper might "implement" rather than "use").
- **Public surface only** — helper sees the package's `__init__.py`, public docstrings, signatures via `dir()` and `help()`. No internal source. More like a real client.
- **Read-only filesystem with import privileges** — helper can import and run, can read public Python files, but not the internal implementation modules. Middle ground.

**Lean**: middle ground. Helper can import + run, can read top-level modules and docstrings, cannot grep internal `_private` modules. Need to operationalise this — possibly via a sandboxed filesystem view.

**Why open**: directly affects discoverability. More-restrictive views punish agents who didn't write good docstrings (which is a real signal). Less-restrictive views let the helper "find anything." Need to test in practice.

## Probe bank size per instance

**Tentative**: ~50 probes per instance.

**Open**: empirically, is 50 the right number? Sweep at publication time (see [`calibration_plan.md`](calibration_plan.md) §5).

## Population sourcing

**Candidates**:

- **Bootstrap from SWE-bench**: re-mine the 11 known Stage III leakage cases plus the broader ~47 P5/P6 patterns from the Feature analysis ([`../feature_analysis/report.md`](../feature_analysis/report.md)). Cheap, fast, validates the protocol works.
- **Fresh scrape**: same `collect/` machinery as SWE-bench but with the Stage III filter inverted (require new top-level symbols). Bigger population, more effort.
- **Hybrid**: bootstrap for v0 (proof-of-concept), fresh scrape for v1.

**Lean**: hybrid. Build v0 on the ~50 known instances we already have, then scale via fresh scrape for v1 once the protocol is validated.

**Why open**: requires knowing how many instances we want for the headline benchmark. If 50-80 is enough (Tau-bench levels), bootstrap is sufficient. If we want 200+, fresh scrape is needed.

## Scope cap policy

**Tentative thresholds for v0**:
- ≤3 new public top-level symbols
- ≤200 lines of gold change
- Single coherent feature (single subsystem)

**Open**:
- Are these the right numbers?
- How to operationalise "single subsystem"? Heuristic: gold patch only modifies files within one Python package directory.
- Should we include "extends an existing public class with new methods" as scope-counting or not?

**Lean**: pick numbers, ship v0, adjust based on what we observe in the population.

## Spec-completeness gate

**Tentative**: needed.

**Open**: how is the gate operationalised?

**Candidates**:

- **Human annotators** (à la Verified rubric). Highest quality. Expensive (~$50/instance × 100 instances = $5k).
- **LLM judge with gold patch as oracle**. Asks "is the issue specific enough that a competent developer could derive a test-compatible signature for every new public symbol?" Cheap. Less reliable.
- **Hybrid**: LLM judge on a wider population, human annotators on the surviving subset. Most cost-efficient.

**Lean**: hybrid. LLM judge first pass to filter the bottom 50%; human annotators on the rest.

**Why open**: requires actual annotation work to determine.

## Probe authoring: human-written vs LLM-derived

**Question**: who writes the ~50 probes per instance?

**Candidates**:

- **All human** — highest quality, $50/probe × 50 probes × 100 instances = $250k. Out of budget.
- **All LLM-generated, human-validated** — LLM authors candidates from the issue + gold tests, humans review/edit. Maybe $5/probe × 50 × 100 = $25k after review. Affordable.
- **Hybrid by tier** — Tier 1 LLM-generated (mechanical from issue text), Tier 2 human-authored (mathematical invariants need expertise), Tier 3 human-authored (adversarial design needs human judgment). Probably $10k for Tier 1 + $10-15k for Tier 2/3.

**Lean**: hybrid by tier. LLM-generates Tier 1 from issue + gold tests; humans author Tier 2 and Tier 3.

**Why open**: requires building an LLM-probe-authoring pipeline and validating its outputs. Worth a small experiment first.

## Whether to show `problem_statement` to the helper

**Open**: at eval time, does the helper see the same `problem_statement` the agent saw, or only the per-probe NL task?

**Pro showing**: gives the helper context, makes probes shorter (don't need to re-state the spec in each probe).

**Against showing**: forces helper to discover the API purely from the agent's code, which is the cleanest test of "is this library usable?"

**Lean**: show it. Tau-bench's user simulator sees the task instruction. Ours should too.

## Multi-reference goldens (deferred)

**Status**: explicitly deferred to v2.

**Path forward when funded** (~$60k):
- Pay 3 expert engineers per instance to write alternative competent implementations
- Use them as multiple validation oracles for probes
- Score = best-of-N across references

**Why this matters**: the highest-leverage thing for breaking the imitation ceiling. v0 ships with single-gold; v2 with multi-reference materially raises the measurement ceiling.

## API-quality LLM-judge as a side diagnostic

**Status**: rejected for headline; possibly kept as side channel.

**If kept**: at eval time, separately have an LLM judge score the agent's API on:
- Naming consistency with the codebase
- Decomposition quality
- Documentation quality
- Coherence with existing patterns

Report alongside the headline `pass^1`. Don't combine into headline (precision concerns).

**Lean**: ship v0 without this. Add in v1 if useful.

## Naming the benchmark

"FeatureBench" is the working name. Alternatives considered:

- Something that emphasises "API design" specifically (not just "features")
- Something that flags it as a Tau-bench-style descendant of SWE-bench

**Lean**: pick later. Working name is fine for now.

## Position relative to SWE-bench's project leadership

**Open**: do we propose this as a SWE-bench-team-led extension (collaborative with the original authors), or as a standalone benchmark from a different team?

**Pros of collaboration**: leverages the existing harness/infrastructure we've already mapped (see [`../harness.md`](../harness.md), [`../architecture.md`](../architecture.md)). Existing community visibility.

**Pros of standalone**: design freedom; not constrained by SWE-bench's existing protocol; can pick a name that doesn't carry the SWE-bench brand.

**Lean**: not a technical decision. User's call.
