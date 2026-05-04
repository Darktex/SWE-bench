# Calibration plan: sweeps and panel runs for the paper

These are the experiments that need to be run **at paper-publication time** to establish the benchmark's noise floors, justify chosen defaults, and characterise reliability. Results inform both the published methodology and the recommended defaults for consumers.

Most of these are one-time costs absorbed by us (the authors). Consumers running the benchmark on their own model will not need to re-run any of these — they use the picked defaults and report their score.

## Summary table of sweeps

| Sweep | Purpose | Outputs | Estimated cost |
|---|---|---|---|
| **Helper-LLM sweep** | Pick the headline helper; quantify helper-relativity | Score deltas across 3-4 candidate helpers; pinned dated alias; published "helper effect" range | $5-8k |
| **Judge-panel sweep** | Pick the consumer-default judge; quantify judge variance on QA probes | Inter-rater agreement (Cohen's κ / Krippendorff's α) per QA probe; per-probe judge-stability score; flag unstable probes | $3-6k |
| **Trial-count (n) sweep** | Justify n=3 (or revise to n=1/2/8); quantify per-instance variance | n-vs-variance curve at fixed agent submission; recommended n | $2-4k |
| **`pass^k` reliability sweep** | Tau-bench-style consistency analysis; show `pass^k` degradation across k | `pass^k` vs k curve for each model in the leaderboard | $5-10k |
| **Probe-bank-size sweep** | Justify ~50 probes/instance; show how reduced banks degrade signal | Per-instance score vs probe count; recommended bank size | $2-4k |
| **Spec-completeness-gate ablation** | Show that gating produces a more reliable benchmark | Score variance pre-gate vs post-gate; flagged-vs-shipped instance comparison | $2-3k |
| **TOTAL one-time publication cost** | | | **~$20-35k** |

Plus the per-eval cost for each reference agent run (n_reference_agents × per_eval_cost). For 5 reference agents at ~$1k/eval = $5k more.

**Grand total publication budget**: ~$25-40k.

## Sweep details

### 1. Helper-LLM sweep

**Question**: how much does the choice of helper LLM affect the score?

**Method**:
- Pick 3-4 candidate helpers: e.g. `claude-sonnet-4-6-<dated>`, `claude-opus-4-7-<dated>`, `gpt-5.<dated>`, `gemini-3.<dated>`.
- Pick 3-5 reference agent submissions spanning a quality range (intentionally weak, mid, strong, gold-equivalent).
- Run the full benchmark with each (helper, agent) pair.
- Tabulate score deltas.

**Outputs**:
- Per-(helper, agent) score table.
- "Helper effect range" — the spread of scores for the same agent across helpers.
- Pick the helper with the best cost/correlation-with-panel ratio for the consumer default.

**Decision criterion for picking the helper**: max of (correlation with panel-average) / (per-call cost). Subject to: the picked helper must successfully drive probes against the gold reference agent ≥95% of the time (basic competence threshold).

**Why dated aliases**: `claude-sonnet-4-6` is a floating tag that occasionally repoints. Bit-stable benchmarks need pinned weights. Use `claude-sonnet-4-6-YYYYMMDD` or whatever Anthropic's dated naming scheme is at publication time.

### 2. Judge-panel sweep (QA probes only)

**Question**: how much do LLM judges disagree on QA-style probe outcomes? Which judges are most trustworthy?

**Method**:
- Identify all type (b) probes in the bank (~30% of total — see [`probe_taxonomy.md`](probe_taxonomy.md)).
- Run 3-5 judge candidates: `claude-opus-4-7-<dated>`, `claude-sonnet-4-6-<dated>`, `gpt-5.<dated>`, `gemini-3.<dated>`, possibly one open-source judge for comparison.
- For each (probe, helper-output, judge) triple, record verdict.
- Compute inter-rater agreement metrics:
  - **Cohen's κ** for pairwise judge comparisons
  - **Krippendorff's α** for the panel as a whole
  - Per-probe agreement rate — flags "judge-unstable probes"

**Outputs**:
- Per-probe judge-stability score (publish in dataset metadata).
- Picked single judge for consumer default (criterion: high agreement with panel majority + reasonable cost).
- Flagged unstable probes get a metadata tag — consumers can choose to drop them.

**Decision rule for unstable probes**: target Cohen's κ > 0.8 with the panel majority. Probes below this are:
- (a) reformulated to make the assertion crisper, or
- (b) dropped with a documentation note.

**Investigation when judges disagree**: as user proposed, distinguish:
- High-disagreement on probes that are *genuinely ambiguous* (spec admits multiple outcomes) → reformulate the spec to a multi-outcome check (like P8 in the worked example), or drop.
- High-disagreement on probes that *should* be clear → indicates judge incompetence or correlated prompt-template bias. Vary prompt templates across judges to break correlated error.

### 3. Trial-count (n) sweep

**Question**: is n=3 trials per probe necessary? Does helper variance flatten quickly, justifying n=1?

**Method**:
- Fix one reference agent submission (mid-quality).
- Fix the helper (best from sweep #1).
- Run each probe at n ∈ {1, 2, 4, 8, 16}.
- For each n, compute per-probe `pass^1` estimate and its sampling variance.
- Plot variance vs n.

**Outputs**:
- Variance-vs-n curve.
- Recommended n for consumer default. If variance is small at n=1, can drop to n=1 (cheaper). If variance is large at n=3 still, raise to n=4-8.

**Decision criterion**: pick smallest n such that the per-instance score variance is within ±2pp at the 95% CI level. If n=3 gets us there, keep it.

**Why this matters**: directly drives consumer cost. Going from n=3 → n=1 is a 3x cost reduction. Going from n=3 → n=8 is a ~2.7x cost increase.

### 4. `pass^k` reliability sweep (Tau-bench-style)

**Question**: how reliably can the helper drive each agent's library across multiple re-rolls? (Distinct from sweep #3 — that's about *variance estimation*; this is about *reliability characterisation*.)

**Method**:
- For each agent in the leaderboard table, run k ∈ {1, 2, 4, 8, 16, 32} re-rolls of the full eval.
- Compute `pass^k` (probability all k succeed) and `pass@k` (probability at least one succeeds) per task.
- Plot both curves.

**Outputs**:
- `pass^k` vs k curve, like Tau-bench's Figure 4.
- Discussion in the paper: how much does agent-helper-pair reliability degrade with k?
- Provides a "reliability premium" alongside the headline `pass^1`.

**Why separate from sweep #3**: sweep #3 fixes one agent and measures helper variance for n-tuning. Sweep #4 varies across agents and measures reliability for the published reliability story. Different things.

### 5. Probe-bank-size sweep

**Question**: are ~50 probes per instance the right size? Does 25 give the same signal? Does 100 give a better one?

**Method**:
- For each instance, take the full ~50 probes.
- Subsample at sizes {10, 20, 30, 40, 50}.
- Compute per-instance score on each subsample over 100 random subsamplings.
- Measure score distribution.

**Outputs**:
- Per-instance score distribution at each bank size.
- Recommended bank size: smallest size where ranking of agents is stable.

**Cost-quality tradeoff**: bank size linearly multiplies consumer cost. If 30 probes give 90% of the signal of 50, drop to 30. If 30 has noticeably noisier rankings, keep 50.

### 6. Spec-completeness-gate ablation

**Question**: does the construction-time spec-completeness gate actually improve benchmark reliability?

**Method**:
- Construct two versions of the benchmark: one with the gate applied (~100 instances), one without (~150-200 instances including under-specified ones).
- Run reference agents on both.
- Compare: score variance, inter-agent ranking stability.

**Outputs**:
- Quantified improvement from gating.
- Sanity check: gated benchmark should have lower per-instance variance and more stable agent rankings.

**Why this matters**: the worked example showed that under-specified instances penalise faithful-to-spec agents arbitrarily. The gate is meant to fix this. We should verify it does.

## Calibration data published with the benchmark

At paper publication, the dataset/benchmark website should include:

- The pinned helper version (dated alias).
- The pinned consumer judge.
- A table of "published with these helpers/judges; here are the score deltas" so consumers can interpret their numbers.
- Per-probe judge-stability scores (metadata flag for unstable probes).
- Recommended n.
- Recommended probe-bank size.
- The full sweep curves as supplementary figures.

## Re-calibration policy

After publication, the ecosystem will improve. Helpers will get smarter; new judges will appear. Policy options:

**Option A (Tau-bench's approach)**: pin once, never re-calibrate. Benchmark scores are comparable forever within the pinned configuration. Drift is real but accepted.

**Option B (versioned re-calibration)**: every ~12 months, re-run sweeps with newer helpers/judges. Publish "v2" of the benchmark with new defaults. Old scores stay valid in v1; new scores in v2.

Recommended: **A for v0 simplicity, B as a long-term path** if the benchmark survives.

## Open dependencies

These calibration sweeps depend on having:

- A small reference set of agent submissions across a quality range (3-5 agents). May need to construct deliberately weak/strong submissions if natural ones don't span the range.
- The full probe bank constructed and validated against gold (sweeps run *after* construction is done).
- Compute budget (~$25-40k) approved.

If any of these aren't available, the sweep order should be: pick a single helper and judge based on cost/competence priors → run the benchmark → publish v0 → fund and run sweeps for v1.
