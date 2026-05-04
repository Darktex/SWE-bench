# SWE-bench Verified

Notes on Chowdhury, Aung, Chan, Jaffe, Sherburn, Starace et al. (with original SWE-bench authors), "Introducing SWE-bench Verified", OpenAI Preparedness, August 13, 2024.

## Why it exists

Built as part of OpenAI's **Preparedness Framework**, tracking the *Model Autonomy* risk category (specifically the Medium risk level). The team tried to use SWE-bench as-is and identified three systematic ways the original benchmark **underestimates** agent capability:

1. **Overly-specific or unrelated F2P tests** — valid fixes get rejected because the test asserts something the issue text doesn't actually require.
2. **Underspecified issue descriptions** — the problem statement is too ambiguous to determine what "solved" means.
3. **Flaky/unreliable dev environments** — install or test execution fails for environment reasons unrelated to the patch, and a correct solution is scored 0.

> Canonical illustration: `scikit-learn__scikit-learn-14520`. The issue says "copy param ignored in TfidfVectorizer." The F2P test from the original PR demands the solution raise a `DeprecationWarning` whose message exactly matches wording from the PR discussion — text the agent never sees. There is no path from the issue text to passing that test.

The Verified release was **co-released with the new Docker-based harness in this repo** (the `harness/` we work with) — so the August 2024 harness rewrite and Verified are siblings.

Verified **supersedes the original test set and Lite** as the canonical evaluation reporting target.

## Annotation methodology

- **93 professional Python developers** were screened via onboarding tests built from **50 OpenAI-engineer-hand-labeled gold samples**.
- They annotated **1,699 random samples** drawn from the SWE-bench test set (~74% of the 2,294).
- **Each sample labeled by 3 independent annotators**, ensembled by **taking the max severity** across the three. Conservative on purpose: "higher false-positive rate in removing samples, but ... higher confidence in sample quality."
- Annotators were Python-experienced but not necessarily codebase experts; given time to familiarize themselves.

### Rubric (severity 0–3; 0/1 minor, 2/3 severe → discard)

**Criterion 1: Is the problem statement well-specified?**
- **0** — Well-specified; clear what success looks like.
- **1** — Some blanks to fill in, but a sensible interpretation exists.
- **2** — Vague; ambiguous; unclear what success looks like.
- **3** — Nearly impossible to understand the ask without further info.

**Criterion 2: How valid are the F2P evaluation criteria?**
Same 0–3 scale. (The blog post truncates the verbal definitions for this criterion; full text is in the published rubric.)

**Criterion 3: Difficulty** — annotators estimate developer wall-clock time, bucketed:
- `<15 min`
- `15 min – 1 hour`
- `1–4 hours`
- `>4 hours`

**Criterion 4: "Other major issues"** — free-form flag for things like F2P tests being easily gamed (a trivial patch passes the test without solving the problem).

## Filtering & sampling for the 500

Inclusion rule:
- Drop any sample where issue-specification ensemble label ≥ 2, OR
- Drop any sample where F2P-validity ensemble label ≥ 2, OR
- Drop any sample with any "other major issues" flag.
- Because of max-severity ensembling, this is equivalent to **"any one of three annotators flagged it ≥ 2 → out."**

After filtering, the 500 are sampled by:
1. **Include as many ≥1-hour samples as possible** (preserve the hard tail).
2. Randomly sample the remainder to hit 500.

OpenAI also released **all 1,699 annotations**, including dropped ones — that's why the dataset row carries the `difficulty` field (see `docs/guides/datasets.md:67-69`).

## Numbers

### Filtering rates on the 1,699 base
- **38.3%** flagged for underspecified problem statements.
- **61.1%** flagged for unfair F2P tests.
- **68.3% total filtered out** — i.e. **only ~32% of original SWE-bench tasks survive the rubric**.

### Difficulty subsets (annotation-derived, ship inside the dataset)
- "Easy" — **196 samples, <15-minute fix**.
- "Hard" — **45 samples, >1-hour fix**.

### Distribution shift vs. original
- Original SWE-bench: **77.8%** of samples estimated <1 hour to complete.
- SWE-bench Lite & Verified: **<10%** take >1 hour.
- *Mechanism differs*: Lite subsampled for easy; Verified removed *infeasible*. Stratified by difficulty bucket, **Verified scores higher than original within every bucket** (most pronounced in the two easiest buckets) — confirms the gain isn't just composition.

### Performance (GPT-4o = `gpt-4o-2024-05-13`, single seed, default scaffold hyperparameters)
- **33.2% on Verified** with the best scaffold (**Agentless**), versus **16% on the original SWE-bench**. >2×.
- Scaffolds tested: Agentless, AutoCodeRover, Moatless Tools, Aider, SWE-Agent.
- For context (as of Aug 5, 2024 leaderboard): top agents 20% on SWE-bench, 43% on Lite.
- **Scaffold variance dominates model variance**: GPT-4 on Lite ranges from 2.7% (early RAG) to 28.3% (CodeR).

## Implications for working in this repo

- **Verified is the canonical metric** — Lite is positioned as "faster iteration only."
- The **`difficulty` field** is unique to Verified row schemas. Anything in the harness/grading paths that wants difficulty-stratified reporting should key off this.
- The **patch-application repair logic** in the harness (paper Appendix A.4 step 6, implemented as `GIT_APPLY_CMDS` cascade in `run_evaluation.py:64-68`) exists precisely to mitigate Verified failure modes #1/#3. When we touch that code, the regression risk is "valid solutions get scored 0 because of patch flake" — exactly what Verified was designed to surface. See [`harness.md`](harness.md).
- The **containerized Docker harness in this repo** is the harness OpenAI used to produce the 33.2% number.

## Limitations explicitly called out
- Static dataset → pretraining contamination risk on public GitHub.
- Annotators were Python-experienced but not codebase experts; "other major issues" capture is best-effort.
- SWE-bench (any variant) only covers a narrow slice of Model Autonomy.

## Authorship & provenance
- OpenAI Preparedness leads (Chowdhury, Aung, Chan, Jaffe, Sherburn, Starace — equal contribution).
- Joint with original SWE-bench authors (Jimenez, Yang, Wettig, Yao, Pei, Press, Narasimhan).
- Concurrent inspiration: **Agentless** (Xia et al., arXiv:2407.01489) — the scaffold that hit 33.2%.
- Original observation that motivated the campaign credited to **Tao Lin**.
- Released alongside the new containerized Docker harness — so the v2 evaluation infrastructure and Verified are tightly coupled.

## Source
Post URL: https://openai.com/index/introducing-swe-bench-verified/ (Cloudflare bot mitigation may block direct fetch — content captured from the rendered page, Aug 13 2024, updated Feb 24 2025).
