# Probe taxonomy

Probes are the unit of evaluation. Each probe is a `(natural-language task, deterministic outcome check)` pair. The helper LLM at eval time receives the task, drives the agent's library to satisfy it, and the harness checks the outcome.

This file defines the kinds of probes, why each kind exists, and how to author them.

## Two cross-cutting axes

Every probe sits at the intersection of two axes:

### Axis 1: tier (purpose)

| Tier | Purpose | Source of truth | Imitation-ceiling impact |
|---|---|---|---|
| **Tier 1 — Behavioural** | Test what the issue text explicitly specifies | `problem_statement` | Sits *at* gold |
| **Tier 2 — Property-based** | Test mathematical/semantic invariants the spec implies | Domain knowledge | Independent of gold's tests |
| **Tier 3 — Adversarial / above-gold** | Test edge cases, robustness, numerical stability | Authored by us with knowledge of common bugs | Can exceed gold |

> **Why three tiers**: Tier 1 alone reproduces SWE-bench's gold-imitation ceiling. Tier 2 + 3 are what break it. A hyperintelligent agent that catches numerical bugs in gold's `cross` implementation has a measurable pass on Tier 3 probes that gold itself fails. **The ceiling lives in the probe bank, not in the eval mechanism.** This is the answer to the "we can never measure above-gold" objection.

### Axis 2: type (mechanism)

| Type | What it is | Outcome check | Examples |
|---|---|---|---|
| **(a) NL-unit-test** | Helper translates NL → Python at runtime, returns a value | **Rule-based** (numerical equality, list comparison, exception type match) | "Compute cross of [1,0,0] and [0,1,0], return as list" → `[0,0,1]` |
| **(b) QA-style end-to-end** | Helper drives a system end-to-end (browser, server, CLI), produces an observable end-state | **Judge-based** for ambiguous outputs (screenshots, free-form text); **rule-based** when the end-state is structured (DOM tree, network logs, file system, exit code) | "Navigate to /signup, fill form, submit, verify success message" |

> **Side note — push checks down the stack**: For type (b), prefer rule-checkable end-state over perception-required end-state. DOM > screenshot. Network log > visual confirmation. Exit code + stdout match > "looks reasonable." Reserve LLM-judge perception checks for cases where there's literally no other option. Tau-bench's whole construction discipline was keeping their (b)-style probes in the rule-checkable column.

For library-style features (most of SWE-bench), type (a) dominates. For product-style features (UIs, CLIs, services — the future software-factory direction), type (b) becomes essential. v0 of FeatureBench is library-style → expect ~80% type (a), ~20% type (b).

## Tier 1 — Behavioural probes

**Source**: directly derived from `problem_statement`.

**Authoring discipline**:
- Read the issue text. Identify each behavioural claim ("function should return cross product of inputs").
- For each claim, write a probe whose task is a faithful instance of that claim.
- The check is whatever the issue says the result should be.

**Example** (from `pydata__xarray-5365`, see [`worked_example.md`](worked_example.md)):

```
P1 — basic 3D cross product
Task: "Compute the vector cross product of [1, 2, 3] and [4, 5, 6]
       using this xarray library. Return the result as a Python list."
Check: result == [-3, 6, -3]
```

**Validation**: every Tier 1 probe must pass against gold.

**What Tier 1 measures**: implementation correctness on the spec. An agent that built the right thing passes Tier 1. An agent that didn't fails. Same as SWE-bench, restated.

## Tier 2 — Property-based probes

**Source**: domain knowledge / mathematical invariants implied (but not explicitly tested) by the spec.

**Authoring discipline**:
- Identify properties the function/feature *must* satisfy by definition or by mathematics.
- Write probes whose check verifies the property over multiple inputs (often randomised).

**Example** (cross product):

```
P3 — anti-commutativity
Task: "For 100 random pairs of 3D vectors (a, b), compute cross(a, b)
       and cross(b, a). Verify cross(a, b) == -cross(b, a) within
       tolerance 1e-9 for every pair. Return the count of pairs
       satisfying this."
Check: count == 100
```

**Validation**: every Tier 2 probe must pass against gold (otherwise the property is wrong or gold has a bug — flag for review).

**What Tier 2 measures**: correctness *independent of API surface*. The probe doesn't care whether the function is `xr.cross`, `xr.linalg.cross`, `DataArray.cross`, or anything else — the property holds or it doesn't. This is the tier that makes the benchmark robust to API divergence.

**Caveat**: hard to write at scale for non-mathematical features. For algorithmic / numerical features (cross product, polynomial fitting, statistical tests), property-based is natural. For domain features ("add a Django ORM operation"), property-based is harder — may require leaning more on Tier 1 + Tier 3.

## Tier 3 — Adversarial / above-gold probes

**Source**: things gold's tests *don't* check but a careful engineer would.

**Authoring discipline**:
- Adversarially probe: malformed input, edge cases, numerical instability, type mismatches, large inputs, sparse inputs.
- For each, decide: should the implementation raise informatively, return a sensible value, or both are acceptable?
- Write the check to accept all reasonable behaviours. Reject only "silently wrong."

**Example** (cross product):

```
P6 — numerical stability on near-parallel vectors
Task: "Compute cross([1.0, 1e-10, 0.0], [1.0, 0.0, 0.0]). Compare the
       magnitude of the result to numpy.cross's result on identical
       inputs. Return the relative error."
Check: relative_error < 1e-6
       (Construction-time: measure gold's relative error; if gold
        passes at 1e-3 but numpy hits 1e-9, set threshold to numpy's
        level — a numerically careful agent that beats gold will
        pass; gold passes barely.)
```

> **Side note — multiple-valid-outcome probes**: Tau-bench engineers their tasks to have a unique valid outcome state. We have to do the same — except where the *spec* admits multiple valid behaviours. For "size mismatch on cross product," gold pads with zeros; another reasonable agent might raise a `ValueError`. Both are acceptable. The check should accept either:
>
> ```
> P8 — mismatched-size handling
> Task: "Try cross of size-2 [1,2] with size-3 [4,5,6] along the same dim.
>        Library may either pad-and-compute or raise an informative ValueError.
>        Report which behavior occurred and the result/exception."
> Check: result == [-12, 6, -3] (pad-and-compute path)
>        OR raises ValueError with message containing 'size'/'dim'/'length'
> ```
>
> This is how we *avoid* punishing legitimate divergence. It's also harder to author than single-outcome probes — requires the author to think through the design space.

**What Tier 3 measures**: above-gold capability. A numerically-careful agent passes Tier 3 probes that gold itself might fail. This is the mechanism for measuring superhuman performance — it can't exceed what we choose to test.

## Probe bank size per instance

**Tentative**: ~50 probes per instance, distributed roughly:
- Tier 1: ~50% (the floor — must work)
- Tier 2: ~30% (correctness independent of API)
- Tier 3: ~20% (above-gold candidates)

50 is in line with Tau-bench's per-domain task count (115 retail, 50 airline). Higher gives stronger signal at higher cost. Lower risks coverage gaps. **Open question** — see [`open_questions.md`](open_questions.md).

## Construction-time validation

For every probe in the bank, **before publication**:

1. Run probe against **gold's implementation**. Must pass at the configured tolerance.
2. If a probe fails on gold:
   - Tier 1 → bug in the probe; fix or drop
   - Tier 2 → either the property is wrong, or gold has a bug → flag for human review (this is potentially a benchmark contribution: discovering gold bugs)
   - Tier 3 → check threshold: if gold genuinely fails, that's the point of Tier 3 — keep with caveat
3. Run probe against **`n=3` re-rolls of the helper** to verify it's not flaky on a correct implementation
4. For type (b) probes: run against the panel of judges to verify high inter-rater agreement (target Cohen's κ > 0.8)

This is mandatory authoring discipline. A probe that doesn't pass validation isn't shipped.

## What goes into the dataset row

Per instance:

```python
{
  # SWE-bench-compatible fields
  "instance_id": str,
  "repo": str,
  "base_commit": str,
  "problem_statement": str,
  "version": str,
  "patch": str,                # gold implementation (used for construction validation)

  # FeatureBench-specific
  "probe_bank": [
    {
      "probe_id": str,
      "tier": "behavioural" | "property" | "adversarial",
      "type": "nl_unit_test" | "qa_end_to_end",
      "task_nl": str,             # the NL instruction the helper sees
      "outcome_check": {          # how to verify
        "kind": "rule" | "judge",
        "spec": ...,              # rule expression OR judge prompt template
      },
      "construction_validated": True,
      "judge_stability": float,   # for type (b), Cohen's κ from panel
    },
    ...
  ],
}
```

## Worked end-to-end example

See [`worked_example.md`](worked_example.md) for the full walkthrough on `pydata__xarray-5365` with 8 probes spanning all three tiers.
