# Rationale: design history and rejected alternatives

This file is the design narrative. It captures *why* FeatureBench is shaped the way it is, what we considered and rejected, and the user's specific framings that shaped each decision. Future Claudes reading this should be able to reconstruct the argument, not just the conclusion.

The brainstorm proceeded roughly chronologically through these topics. Reading top to bottom traces the evolution.

---

## Why a new benchmark at all

User's framing:

> *"SWE-bench is issue-only, and mostly fixes and minor additions. Also, it is generally a benchmark for models and not for agents (model + harness, e.g. Claude + Claude Code). Adding Internet access risks that the model starts cheating. Getting to a software factory benchmark from here requires fixing many things: (1) Graduate into measuring the models' ability to add actual new features. (2) Introduce an anti-cheating checker for harnesses with Internet access. (3) Expand the unit from a single PR to a larger unit (release, milestone etc)."*

We're tackling (1) only. (2) and (3) are explicitly deferred. The reason to do (1) first: it isolates the **naming/architecture-divergence problem** at small scale where it's tractable. Once solved at single-PR feature scope, the same machinery generalises upward.

The "FixBench" critique came earlier in the brainstorm and was empirically validated: of the 160 Feature-tagged instances I sampled (heuristic detection), **80 (50%) are pure line edits, 70 (44%) only add methods to existing classes**. Only ~30% introduce any new top-level public symbol. So SWE-bench is mechanically a fix-and-tweak benchmark by composition. See [`../feature_analysis/report.md`](../feature_analysis/report.md).

**The thing that distinguishes FeatureBench**: it's targeted at the population SWE-bench/Verified deliberately exclude. Stage III's filter drops "test references new symbol from δ" cases; Verified's annotators caught all 11 such suspects we identified. That's the population FeatureBench runs *toward*.

---

## Cheating defence trajectory

User's initial concern:

> *"I was thinking about showing the f2p tests to the agent. I'm worried that it may introduce cheating."*

We considered three escalating cheating defences:

1. **Held-out F2P tests.** Show subset to agent as spec, hold subset for grading. Cheating defence is "agent can't game what it doesn't see." This was the leading approach for a while.

2. **Restricted Stage 2 shim grammar.** Agent submits Stage 1 (implementation), then sees F2P tests and submits Stage 2 (only re-exports + trivial parameter-rename wrappers). Grammar enforced via AST. Allowed: `from X import Y as Z`, module-level rebinds, trivial wrappers like `def f(...): return _f(args, renamed_kwarg=old)`. Disallowed: conditionals, loops, arithmetic, anything that smuggles implementation into the shim.

3. **Tau-bench-style runtime adaptation.** Agent submits once. Helper LLM at eval time discovers the API and writes throwaway adapter code to satisfy probes. No agent-submitted shim at all. The "adapter" is fully eval-side and disposable.

We landed on **(3)**. Reasons:

- Approach (1) recreated the leakage problem — once the agent saw F2P tests, the gold's exact API was leaked. The point of FeatureBench was avoiding *that*.
- Approach (2) required defining a shim grammar precisely. Hard to get right; restrictions either too tight (can't rescue legitimate divergence like parameter renames) or too loose (smuggles implementation logic into wrappers).
- Approach (3) sidesteps both issues. The agent never sees probes; cheating is structurally impossible. The helper at runtime handles divergence with the full expressiveness of Python rather than a constrained grammar.

User's pushback when I (assistant) slipped back to "shim" language mid-brainstorm:

> *"hang on, I thought we moved away from shims towards tau-style live generation of tests"*

This was an important correction. The shim/adapter language is tempting because it captures the same intuition (bridge API divergence), but in (3) the bridging is throwaway helper code, not an agent-submitted artifact. Future Claudes should resist this confusion.

---

## The "API design vs implementation" wedge

User pushed hard on a structural point:

> *"What sucks about [stub injection] though is that we would lose the ability to measure how good the model is at making APIs."* … *"Any sw project is composed of API design, and implementation. SWE-Bench focuses almost entirely on implementation and makes us all blind about the models ability to design and architect things competently — which also kinda shows. So, getting this right will create a truly influential benchmark."*

This caused us to reject **stub injection** (where we'd inject empty `def cross(*args): raise NotImplementedError(...)` stubs at the right module paths to pin naming, then ask the agent to fill in). Stub injection cleanly solves the naming problem but **removes API design as a measured skill** — the agent is no longer choosing names, signatures, or decompositions.

Several recovery proposals were considered:

- **Tiered stubs** (full → signature-only → name-only → bare-name-list). Different difficulty levels. Each tier would be a separately scorable benchmark. Useful but feels like proliferation.
- **Re-export shim**: agent designs internal API freely, submits a small public-API re-export layer. Internal architecture is the design surface measured. Considered viable but requires defining the "shim surface" precisely.
- **Two-score reporting**: separately measure implementation correctness (via tests/probes) and design quality (via LLM judges or structural metrics). Side-channel diagnostic, not headline.
- **Multi-reference construction**: collect 3-5 alternative competent implementations per instance, score against the closest match. Most ambitious. Expensive (~$60k for 100 instances × 3 references). The most credible path to break the imitation ceiling — kept as future work.

Tau-bench's state-based eval pattern then became the unifying answer. The key insight:

> The "adapter" doesn't have to be agent-submitted. It can be the eval-time helper LLM, writing throwaway code per probe to bridge whatever API the agent built to whatever the probe needs.

This preserves API design as a skill being measured (the agent picks names, signatures, architecture freely) while making divergence non-fatal (the helper bridges at runtime).

---

## The imitation-ceiling problem

User identified a structural ceiling:

> *"This shows that the absolute ceiling here is really what some other developer has done. Which is not a very high ceiling at all: what if we had a hyperintelligent coding agent that actually did better? This benchmark would not show it."*

Initially I (assistant) framed this as a fundamental obstacle. Then we realised: **the ceiling lives in the probe bank, not in the eval mechanism**. Once we abandoned gold's tests as the eval signal and authored probes ourselves:

- Tier 1 probes (derived from issue text) → ceiling at "what the issue specifies"
- Tier 2 probes (mathematical invariants) → ceiling at "definitional correctness," gold-independent
- Tier 3 probes (adversarial / above-gold) → ceiling wherever we author it

So a hyperintelligent agent that fixes a numerical bug gold has would pass an adversarial probe gold fails — and we have a measurable above-gold signal.

This reframe was important. Future Claudes should remember: **gold is one validator that probes are well-formed (every probe must pass against gold), not the only oracle**.

---

## The Tau-bench mapping

Yao et al. 2024, [arXiv:2406.12045](https://arxiv.org/abs/2406.12045). Read the paper if you haven't — it's the architectural inspiration.

**Tau-bench** evaluates conversational agents in retail/airline domains. Three components: simulated user (LLM at temperature 1.0), agent (LLM with tool calls), and a database+API environment with a domain policy. Eval is **state-based**: compare final database state to annotated ground-truth state. Plus substring checks on agent's user-facing messages. Both rule-based, deterministic. **No LLM-as-judge.**

What we transplant:

| Tau-bench element | FeatureBench analog |
|---|---|
| Simulated user (LLM) | Helper LLM (Sonnet 4.6, runs probes against agent's library) |
| Database state | Library behaviour: return values, side effects, exceptions |
| Annotated ground-truth state | Probe outcome check |
| Domain policy | `problem_statement` + invariants encoded in Tier 2 probes |
| Engineered uniqueness of outcome | Tier 1 probes have unique answers; Tier 3 multi-outcome probes accept multiple valid behaviours |
| `pass^1` headline + `pass^k` consistency analysis | Same |

User's important clarification while I was sloppy:

> *"Tau-bench is actually NOT LLM-as-judge."*

I had been calling Tau-bench's approach "LLM-judge-like." Wrong. Tau-bench's grading is **rule-based on final state**; the LLM is in the loop only as a *user simulator*, not as a grader. The same discipline applies to FeatureBench: keep the *check* rule-based wherever possible. Only use LLM judges for type (b) probes where the end-state genuinely requires perception/interpretation.

---

## Helper-relativity and shikata ga nai

User's call:

> *"There is no way to not be helper-relative. We would publish a table with the scores of all major LLMs and draw error bars based on who's the helper before anointing one. The annoying thing with picking an API model like Claude is that what is exposed as Sonnet 4.6 changes over time, so we will have to pin a specific version. But yes, let's accept this limitation — shikata ga nai."*

This is a firm decision. Helper choice affects scores; we accept this and disclose. Calibration table at paper time across 3-4 candidate helpers establishes the noise floor. Pin a dated alias (Tau-bench precedent: `gpt-4-0613`).

---

## Judge precision/recall framework

User offered a clean framework for benchmark scoring:

> *"With benchmarks, we effectively have these options in our design space:*
> *1. Who writes the response (almost always the LLM under test, otherwise what's the point)*
> *2. Who writes the questions (static vs LLM generated. Generally a mix where the first question is from a bank but followups are LLM based)*
> *3. Who scores the episode. LLM judges can do it, but it comes with precision tradeoffs. Rule can do it, but it comes with recall tradeoffs."*

This is the right framing. Rules are high-precision/low-recall; LLM judges are high-recall/low-precision. **Tau-bench's clever move is the hybrid**: LLM-in-loop drives interaction (recall), rule-based check on outcomes (precision). FeatureBench transplants this.

For type (b) probes where rule-checking the end-state isn't possible (screenshots etc.), we accept LLM-judge noise and characterise it via the panel and inter-rater agreement metrics.

User on the QA judging:

> *"For the QA-style, I'm inclined to go with judges anyway because you just can't write rules reliably. We will accept that there is going to be noise there, and we will investigate it by running panels where we check how often a bunch of models agree (Opus, Gemini, GPT, etc) so we get an idea."*

Firm.

---

## Trial count (n) confusion and resolution

We had a moment of confusion about what "k=1" meant. Tau-bench's headline is `pass^1`, but `pass^1` is **estimated from ≥3 trials per task** (per their §5 Methods: *"we run at least 3 trials per task"*). So:

- (A) "Run each probe once, treat binary outcome as the score" — n=1, single-run binary. Cheapest.
- (B) "Compute `pass^1 = E[c/n]` over multiple trials" — Tau-bench's actual leaderboard practice with n≥3.

User initially suggested (A) ("we can afford k=1, even k=2 is something I would avoid") but then accepted (B) when I pointed out the distinction:

> *"Let us tentatively pick B with an action item that we will monitor whether 3x is needed by sweeping and computing the graph."*

So **n=3** is the tentative trial count. The n-sweep at publication time will verify (or motivate dropping to n=1/2). See [`calibration_plan.md`](calibration_plan.md).

---

## Spec-completeness gate

The worked example on `pydata__xarray-5365` exposed a deeper issue: gold's tests cover behaviour the issue text doesn't specify (Variable support, size-1/2 padding). An agent that built faithfully to the issue still fails those probes. This is a **spec-coverage problem**, not a design-quality problem.

Mitigation: **spec-completeness gate at construction time**. Either annotators or an LLM judge with the gold patch as oracle filters instances based on whether the issue specifies enough information for a test-compatible design to be derivable. Verified did this for SWE-bench. We do the same for FeatureBench.

This means FeatureBench will be smaller than the population we mined — only well-specified instances survive. v0 target: ~100 instances after gating.

---

## Multi-reference construction (deferred)

The most ambitious recovery for the imitation-ceiling problem: collect multiple competent implementations per instance, score against the closest match.

Cost estimate from the brainstorm:

> ~100 instances × 3 references × $200/reference = $60k

For 100 instances, that's a real budget but not crazy for a benchmark that aspires to set the standard. Kept as future work for v2 — could materially raise the benchmark's measurement ceiling. v0 ships single-gold per instance.

User didn't reject this; just said we'd ladder to it. Documented in [`open_questions.md`](open_questions.md) as a deferred item.

---

## Scope cap policy

We rejected an aggressive scope cap because the user didn't want "FixBench redux":

> *"I'm actually thinking we should trend towards [LLM-driven runtime probes]."*

But we still need *some* scope discipline because Category 3 architectural divergence is unbounded at large scopes ("build me a webpage"). Tentative cap for v0:

- Single coherent feature
- ≤3 new public top-level symbols
- ≤200 lines of gold change
- Single subsystem

This is roughly the population we found in our P5/P6 analysis. Not a tight rule — open question on exact thresholds. See [`open_questions.md`](open_questions.md).

The scope cap tightens with the spec-completeness gate: only well-specified, narrow-scope features make it to v0. Big features come later, as the methodology matures.

---

## What we explicitly did not solve

Listed for clarity (so future Claudes don't think we forgot):

1. **Internet access for agents.** Out of scope. The benchmark assumes a sandboxed agent. Cheating defence beyond probe-hiding is v2.
2. **Release-scale instances.** Out of scope. Rung 2 of the ladder.
3. **Multi-agent / software-factory orchestration.** Out of scope. Rung 3 of the ladder.
4. **Multi-reference golds.** Acknowledged as the highest-leverage future improvement. Deferred.
5. **API-quality LLM judging as a headline metric.** Considered, rejected as too noisy/circular. May surface as a side diagnostic.
6. **Scoring "design quality" of the agent's submitted code directly.** We grade behaviour via probes; we don't grade the *aesthetics* of the submission. If we wanted to, we'd use LLM judges and accept the precision cost — open question.

---

## User's thinking style note

Important meta-note recorded into memory: the user reasons inductively from concrete examples. Always lead with worked examples (e.g. `pydata__xarray-5365`) before generalising. See `~/.claude/projects/-home-davidet-SWE-bench/memory/user_thinking_style.md`.

This shaped much of the brainstorm — abstract framings consistently lost to concrete walkthroughs. Future Claudes should preserve this style.
