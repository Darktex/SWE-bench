# Protocol

Tau-bench-flavoured execution model adapted for code-feature evaluation. Inspired by Yao et al., "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains" (Sierra, 2024) — see [`../verified.md`](../verified.md) and the cited paper for context.

## High-level shape

```
                    ┌──────────────────────────────────┐
                    │  Construction (one-time)         │
                    │  - Pick instance from base set   │
                    │  - Author probe bank             │
                    │  - Validate every probe vs gold  │
                    │  - Spec-completeness gate        │
                    └──────────────┬───────────────────┘
                                   │
                                   ▼
            ╔══════════════════════════════════════════╗
            ║  Per-evaluation flow (per agent run)     ║
            ╚══════════════════════════════════════════╝
                                   │
        ┌──────────────────────────┴────────────────────────────┐
        ▼                                                        ▼
  STAGE 1 (single-shot agent)                       EVAL (helper-driven probes)
  ──────────────────────────                        ──────────────────────────
   Inputs:                                           For each probe:
   - codebase at base_commit                          - Helper LLM (Sonnet) reads
   - problem_statement (issue text)                     agent's library
                                                      - Helper writes/runs Python
   Output:                                              to satisfy NL probe
   - implementation patch                             - Outcome rule-checked
                                                      - Run n trials
   Locked in. Patch applied to                        - Average → pass rate per probe
   codebase.                                         Aggregate → per-instance score
                                                      Aggregate → benchmark headline
```

The agent submits **once**. There is **no Stage 2 / shim phase**. The "adapter" lives entirely on the eval side and is throwaway code the helper writes per probe. This is the central architectural decision — see [`rationale.md`](rationale.md) for why we discarded the earlier two-stage shim-grammar design.

## Stage 1: agent submission

Identical to SWE-bench's protocol:
- Agent receives `(repo, base_commit, problem_statement)` plus access to the codebase at base_commit.
- Agent does whatever it wants internally (reasoning, planning, tool use — out of scope for the benchmark).
- Agent emits a single unified-diff patch.
- Patch must apply cleanly via the standard `GIT_APPLY_CMDS` cascade (see [`../harness.md`](../harness.md)). Patches that don't apply score 0 immediately.

The agent **does not see** the F2P tests, the probe bank, or anything about how it will be evaluated. It works from `problem_statement` and the codebase only — same blackbox protocol as SWE-bench. This preserves the "did you design without a visible test contract?" property we want to measure.

> **Side note — why not show probes to the agent**: User considered showing F2P tests directly to the agent (briefly, with cheating defences). We landed on the Tau-bench-flavoured approach instead, where probes are *only* visible to the eval-time helper. This sidesteps cheating concerns entirely (the agent can't game probes it never sees) and lets the helper handle naming/architecture divergence at runtime. See [`rationale.md`](rationale.md) §"Cheating defence trajectory".

## Eval-time: the helper-probe loop

After the patch is applied, the codebase is in some new state. The eval loop processes probes one at a time:

```
for probe in probe_bank[instance]:
    for trial in range(n):
        helper_log = run_helper(
            probe_text=probe.task_nl,
            codebase=patched_repo_path,
            allowed_actions=["read source", "run python", "observe outputs"],
        )
        outcome = probe.check(helper_log.final_state)
        record(probe.id, trial, outcome)
    probe_pass_rate[probe.id] = mean(outcomes)

instance_score = aggregate(probe_pass_rate)  # see "Scoring" below
```

### What the helper sees

This is one of the open knobs (see [`open_questions.md`](open_questions.md)). Working assumption:

- **Read-only access** to the patched codebase (`agent's package source` plus any docs/`__init__.py`/docstrings).
- Ability to `import` the agent's package and run Python in a sandboxed REPL.
- The probe's natural-language task instruction.

The helper does **not** see:
- Gold's implementation
- Gold's tests
- The original `problem_statement` — *or does it?* TBD. Arguments both ways:
  - **Showing it**: helps the helper understand context (what was the user trying to add?)
  - **Hiding it**: forces the helper to discover the API purely from the agent's code, which is the cleanest test of "is this library usable?"

Tau-bench's user simulator sees the task instruction (its analog of problem_statement). We'd probably show problem_statement to the helper too. Default: yes.

### Helper LLM choice

- Pinned to a **dated alias** of Claude Sonnet 4.6 (e.g. `claude-sonnet-4-6-20251015`-style — exact version chosen via calibration sweep, see [`calibration_plan.md`](calibration_plan.md)).
- Reason: API models drift. Floating aliases can be silently retrained or quantised; benchmarks need bit-stable references.
- Tau-bench precedent: `gpt-4-0613`.
- The benchmark is **helper-relative**. We accept this and disclose; calibration table at paper publication establishes the noise floor across helper choices.

User said: *"shikata ga nai"* (it can't be helped) on accepting helper-relativity. This is firm.

### Judges for QA probes

Type (b) — QA-style probes that require interpretation of system end-state (e.g. screenshots, complex DOM, free-form text output) — use an **LLM judge** to grade outcome. Two regimes:

- **Publication-time**: panel of 3-5 frontier judges (Opus, GPT-5, Gemini Pro, etc.). Compute inter-rater agreement (Cohen's κ / Krippendorff's α) per probe to identify "judge-stable" probes vs "judge-unstable" probes. Flag the latter.
- **Consumer-time**: a single picked judge (chosen based on cost/agreement-with-panel ratio). Likely Sonnet again for consistency, possibly Opus if the precision premium is worth the cost.

For type (a) — NL-unit-test probes with deterministic value comparisons — **no judge needed**. The check is rule-based on returned values.

## Scoring

### Per-probe (over n trials)

```
probe_pass_rate = (number of successful trials) / n
                ∈ {0, 1/n, 2/n, ..., 1}
```

For n=3 trials this is one of {0, 1/3, 2/3, 1}.

### Per-instance

**Open question** (see [`open_questions.md`](open_questions.md)). Two candidates:

- **Strict**: instance is *resolved* iff every probe has `probe_pass_rate == 1`. Matches SWE-bench's binary spirit. Likely produces low headline numbers.
- **Lenient**: per-instance score is `mean(probe_pass_rate across probes)`, ∈ [0, 1]. Continuous. More tolerant of one flaky probe.

Probable approach: report **both**. Strict goes on the leaderboard (matches SWE-bench/Tau-bench convention); lenient is supplementary diagnostic.

### Headline

Like SWE-bench's `% Resolved` and Tau-bench's `pass^1`: **average per-instance score across the dataset**, expressed as a percentage. Granularity is `1/N_instances`. With ~100 instances, one-instance impact is ~1pp.

### Reliability metric

`pass^k` (à la Tau-bench): probability that **all** k re-rolls succeed. Distinguishes "agent's library is consistently usable by the helper" from "got lucky once."

For headline reporting we use `pass^1` (= average reward = expected per-trial pass rate, **estimated over n trials per probe**). For reliability characterisation we sweep k ≥ 2 in the paper, exactly as Tau-bench does in their Figure 4. See [`calibration_plan.md`](calibration_plan.md).

> **Side note — pass^1 vs single-trial-binary**: There was confusion in our brainstorm between two different things called "k=1":
> - (A) Run each probe **once**, treat binary outcome as the score. n=1.
> - (B) Compute `pass^1 = E[c/n]` over multiple trials. Tau-bench's actual leaderboard practice with n≥3.
>
> We picked (B). User initially said "k=1 should suffice" meaning (A), but Tau-bench reports (B), and (B) is what the leaderboard convention demands. n=3 is the tentative trial count; if helper variance is genuinely low, sweep may justify dropping back to n=1 or n=2 — open question monitored via the n-sweep in the calibration plan.

## What gets reused from SWE-bench

| Reused | Notes |
|---|---|
| Docker isolation per instance | Same `harness/` infrastructure |
| Per-(repo, version) image cache | Same 3-tier cache (base/env/instance) |
| `GIT_APPLY_CMDS` cascade | Same patch-apply discipline |
| Per-repo log parsers | Used for any baseline comparisons against gold tests |
| Instance schema (mostly) | `repo`, `base_commit`, `problem_statement`, `version`, `patch` (gold) |
| Reporting layout | `logs/run_evaluation/<run_id>/<model>/<instance>/` |

## What's new

| New | Notes |
|---|---|
| `probe_bank` field on instance | List of probes (see [`probe_taxonomy.md`](probe_taxonomy.md)) |
| Helper LLM driver | Wraps Sonnet API; sandboxed Python execution |
| Probe outcome checker | Rule-based for (a), judge-based for (b) |
| Per-probe score aggregation | New scoring layer over `harness/grading.py` |
| Spec-completeness gate | Construction-time annotation step |

## What's deliberately not in v0

- **Internet/agent-mode evaluation**: agents must run the benchmark in a sandbox where they can't fetch external solutions. Cheating defence beyond probe-hiding is out of scope until v2.
- **Release-scale instances**: still a single-PR scope. Software-factory roadmap rung is later.
- **Multi-reference golds**: single gold per instance for v0 (used only for construction-time validation of probes). Multi-reference is the highest-leverage thing for breaking the imitation ceiling but is expensive — kept as future work in [`open_questions.md`](open_questions.md).
- **API-quality LLM judging**: we considered this (judges score docstring quality, decomposition, etc.) but rejected for the headline metric. Could be a side-channel diagnostic. Kept open.
