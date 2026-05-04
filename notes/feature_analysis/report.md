# SWE-bench Feature instances: statistical analysis

**Question**: How do the ~167 "Feature"-tagged instances survive Stage III's filter (which forbids F2P tests from referencing symbols newly introduced in the gold solution)?

**Method**: Loaded SWE-bench test split (2,294 instances) directly via `datasets.load_dataset('SWE-bench/SWE-bench')`. Identified feature candidates by issue-title regex, classified each gold patch into structural patterns by parsing the unified diff, then cross-checked against the test patch and SWE-bench Verified.

Reproducible scripts:
- [`classify.py`](classify.py) — pattern detection and aggregation
- [`inspect_leakage.py`](inspect_leakage.py) — Stage III leakage drill-down
- [`check_verified.py`](check_verified.py) — cross-check against Verified
- [`results.json`](results.json) — per-instance machine-readable output

## Caveat on the population

The paper's "167 Feature instances" comes from the authors' classification of GitHub issue labels at construction time. **Issue labels are not stored in the published dataset.** I used a title-keyword heuristic instead (`Add support for X`, `Implement X`, `[Feature]`, `[ENH]`, `Allow ...`, etc.) which produced **160 candidates** — close to but not identical to the paper's 167. Per-repo distribution roughly matches Table 13 (django/matplotlib/sphinx dominate).

## Pattern distribution across 160 feature candidates

A single instance can match multiple patterns (a feature can both add a kwarg and a new method). Percentages are over the 160 instances.

| Pattern | Count | % | Survives Stage III via... |
|---|---:|---:|---|
| **P7 — line edits only** (no new defs/classes) | **80** | **50.0%** | Trivial: no new symbols, nothing for tests to reference |
| **P4 — new method/property on existing class** | **70** | **43.8%** | Test calls `instance.method()` or `getattr(instance, 'name')` — never imports the new method |
| **P1 — new kwarg on existing function** | 28 | 17.5% | Test calls existing function with new arg literal |
| **P5 — new top-level function** | 27 | 16.9% | **Risk pattern.** Survives only if test doesn't reference by name OR name is given in issue |
| **P6 — new top-level class** | 20 | 12.5% | **Risk pattern.** Same as P5 |
| **P3 — new env var / config flag** | 2 | 1.2% | Test sets `os.environ` and calls existing API |
| **P2 — new registry string key** | 1 | 0.6% | Test uses string literal, never the new key as identifier |

> **Half** of all features make zero structural additions — they're literally one-line behaviour changes. Another **44%** add methods to classes that already exist. Only ~30% of features introduce any new top-level symbol.

### Most common pattern combinations (top 12)

```
73    P7_LINE_EDIT_ONLY                                                   ← pure line edit
26    P4_NEW_METHOD                                                       ← add method to existing class
15    P1_NEW_KWARG + P4_NEW_METHOD
10    P5_NEW_TOPLEVEL_FN
 7    P4_NEW_METHOD + P6_NEW_TOPLEVEL_CLASS
 7    P4_NEW_METHOD + P5_NEW_TOPLEVEL_FN + P6_NEW_TOPLEVEL_CLASS
 6    P4_NEW_METHOD + P5_NEW_TOPLEVEL_FN
 5    P1_NEW_KWARG + P4_NEW_METHOD + P6_NEW_TOPLEVEL_CLASS
 4    P1_NEW_KWARG + P7_LINE_EDIT_ONLY                                    ← kwarg added by signature edit
 3    P1_NEW_KWARG + P4_NEW_METHOD + P5_NEW_TOPLEVEL_FN
 2    P3_ENV_VAR + P7_LINE_EDIT_ONLY
 1    P1_NEW_KWARG + P4_NEW_METHOD + P5_NEW_TOPLEVEL_FN + P6_NEW_TOPLEVEL_CLASS
```

### Per-repo distribution (n=160)

| Repo | Count |
|---|---:|
| django | 53 |
| matplotlib | 31 |
| sphinx | 30 |
| scikit-learn | 11 |
| xarray | 10 |
| pytest | 7 |
| sympy | 7 |
| pylint | 6 |
| astropy | 4 |
| flask | 1 |

Largely tracks each repo's overall share in the dataset (django 850 / sympy 386 / scikit-learn 229 etc., per paper Table 10), so feature-vs-bug ratio looks roughly uniform across repos.

## Stage III leakage analysis

Of the 47 instances that introduce a new top-level function or class (P5 ∪ P6), how many have tests that reference those new symbols by name?

**Definition of "leakage suspect"**: gold patch adds top-level `def NAME` or `class NAME` (where `NAME` does not appear on a `-` line in the same diff, ruling out signature changes), AND the test patch's added lines contain `\bNAME\b`.

**Result: 11 of 47 (23%) are leakage suspects.** That's 11 / 160 ≈ 6.9% of all feature candidates and 11 / 2,294 ≈ 0.48% of the full benchmark.

For each suspect, I checked whether the issue text *itself* names the leaked symbol — i.e. whether an LLM reading only the issue could plausibly arrive at the correct name:

| Instance | Leaked symbols | Names given in issue? |
|---|---|---|
| `django__django-12928` | `get_template_directories`, `reset_loaders`, `watch_for_template_changes`, `template_changed`, `is_django_module`, `is_django_path` | **None** |
| `django__django-14463` | `AlterModelTableComment` | **None** (but mirrors `AlterModelTable` naming convention) |
| `matplotlib__matplotlib-18869` | `_parse_to_version_info` | **None** (private helper) |
| `matplotlib__matplotlib-25027` | `PolyQuadMesh` | **None** |
| `pydata__xarray-3733` | `polyval`, `least_squares` | **None** (issue title is "Implement polyfit?") |
| `pydata__xarray-5233` | `convert_calendar`, `interp_calendar`, `date_range`, `date_range_like`, `_should_cftime_be_used` | **4 of 5** named in issue (private helper not given) |
| `pydata__xarray-5365` | `cross` | **Yes** — appears 10× in issue, with full signature in pseudocode |
| `pydata__xarray-6135` | `Tick` | **None** |
| `pydata__xarray-7019` | `list_chunkmanagers`, `guess_chunkmanager`, `get_chunked_array_type`, `is_chunked_array`, `DaskManager`, `ChunkManagerEntrypoint` | **None** |
| `sphinx-doc__sphinx-7593` | `KeyboardTransform` | **None** |
| `sympy__sympy-18667` | `schur_partition`, `SchurNumber` | **1 of 2** (`SchurNumber` named, `schur_partition` not) |

**Tally of issue-naming completeness:**
- Fully specified (1): xarray-5365
- Mostly specified (1): xarray-5233
- Partially / convention-implied (2): django-14463, sympy-18667
- **Not specified at all (7)**: django-12928, matplotlib-18869, matplotlib-25027, xarray-3733, xarray-6135, xarray-7019, sphinx-7593

For those 7, an LLM that produces a *correct* implementation under different names will fail the F2P test through no fault of its reasoning. This is exactly the failure mode OpenAI's Verified annotation campaign was built to surface (per the OpenAI post: "the unit tests used to evaluate the correctness of a solution are often overly specific").

## Direct cross-check: Stage III leakage suspects vs SWE-bench Verified

If the Verified annotation campaign worked as advertised, none of these 11 suspects should be in the 500-instance Verified subset.

```
$ python notes/feature_analysis/check_verified.py
SWE-bench Verified size: 500

Suspects IN Verified: 0
Suspects NOT in Verified: 11
   django__django-12928
   django__django-14463
   matplotlib__matplotlib-18869
   matplotlib__matplotlib-25027
   pydata__xarray-3733
   pydata__xarray-5233      ← had 4/5 names given, still excluded
   pydata__xarray-5365      ← had ALL names given, still excluded
   pydata__xarray-6135
   pydata__xarray-7019
   sphinx-doc__sphinx-7593
   sympy__sympy-18667
```

**Verified excluded all 11 suspects**, including the two cases where the issue actually names the symbols. This is consistent with the Verified rubric being conservative (max-severity ensemble; any one of three annotators flagging it ≥ 2 → out).

For broader context: of my 160 feature candidates, **only 13 (8.1%) made it into Verified**. The other 147 were filtered out — bug-fix instances pass through Verified at a much higher rate.

## Conclusions

1. **The "FixBench" critique is half-right.** Of the 160 feature-tagged instances, **80 (50%) make pure line-edits with no structural additions** and another **70 (44%) only add methods to pre-existing classes**. Mechanically these look more like behaviour-tweaks than genuine feature work. Only 47 (29%) introduce a new top-level symbol.

2. **Stage III's filter is real but imperfect.** The paper §2.1 / Appendix A.3 says instances with tests referencing newly-introduced δ symbols are excluded. In practice **11 such instances slipped through into the published 2,294** — and the filter implementation is not in the open-source `swebench/collect/` code, so it must have been applied offline.

3. **For 7 of those 11, the issue text gives no symbol names.** An agent producing a correct alternative implementation would fail. This is concrete evidence for the OpenAI Preparedness team's claim that original SWE-bench underestimates capability.

4. **SWE-bench Verified caught all 11.** The Verified rubric (cap any-severity-≥-2 issues) successfully removed every leakage suspect I identified, even the one (`xarray-5365`) where the issue arguably specifies the names completely. This is empirical validation that Verified is the more reliable benchmark for "did the model solve it" judgements — at the cost of being more aggressive.

5. **The headline takeaway**: SWE-bench is not "FixBench" — about 30% of the feature-tagged instances do introduce new top-level symbols. But it is also not testing the hardest version of "feature work" (the kind where the agent must invent a brand-new public API). The cases that *would* test that hardest version are exactly the ones Stage III drops, and the residual leakage past Stage III is what Verified cleaned up.

## Confirmation: would a renamed implementation actually fail the test?

To rule out spurious leakage flags (e.g. tests that reference a symbol via `__getattr__`, re-exports, or pure string literals), I fetched each test file at the prediction-time state — the file content at `base_commit` plus the test_patch applied — and classified every leaked-symbol reference into one of:

- **STRICT (direct import)** — `from X import SYMBOL` somewhere in the file. Any renamed implementation that doesn't also expose the same name at the same import path fails.
- **STRICT (module attribute access)** — `module.SYMBOL(...)`. Renames fail unless a re-export shim is added.
- **FLEXIBLE (string literal only)** — `SYMBOL` appears only inside string literals (regex match patterns, `parametrize` keys, etc.). The Python identifier can be renamed.

Script: [`verify_leakage.py`](verify_leakage.py); raw output saved to [`verification.json`](verification.json).

| Instance | Verdict | How the test references the symbol |
|---|---|---|
| `django__django-12928` | **STRICT** | `autoreload.template_changed(...)`, `autoreload.watch_for_template_changes(...)`, `@mock.patch('django.template.autoreload.reset_loaders')`, etc. — all module attribute access |
| `django__django-14463` | **STRICT** | `migrations.AlterModelTableComment("Pony", ...)` — module attribute access |
| `matplotlib__matplotlib-18869` | **STRICT** | `matplotlib._parse_to_version_info(version_str)` — module attribute access |
| `matplotlib__matplotlib-25027` | **FLEXIBLE** | Symbol appears only as `match="Setting a PolyQuadMesh"` inside a `pytest.warns(...)` call — a **regex against the warning text**, not a Python identifier |
| `pydata__xarray-3733` | **STRICT** | `xr.polyval(...)` and multi-line `from xarray.core.duck_array_ops import (..., least_squares, ...)` |
| `pydata__xarray-5233` | **STRICT** | `from xarray.coding.calendar_ops import convert_calendar, interp_calendar` and `from xarray.coding.cftime_offsets import date_range` |
| `pydata__xarray-5365` | **STRICT** | `xr.cross(...)` — module attribute access |
| `pydata__xarray-6135` | **STRICT** | Multi-line `from xarray.coding.cftime_offsets import (..., Tick, ...)` |
| `pydata__xarray-7019` | **STRICT** | `from xarray.core.daskmanager import DaskManager`, plus multi-line imports of `list_chunkmanagers`, `guess_chunkmanager`, `get_chunked_array_type`, `is_chunked_array`, `ChunkManagerEntrypoint` |
| `sphinx-doc__sphinx-7593` | **STRICT** | `from sphinx.builders.html.transforms import KeyboardTransform` |
| `sympy__sympy-18667` | **STRICT** | `from sympy.combinatorics.schur_number import schur_partition, SchurNumber` |

> **10 of 11 confirmed.** The leakage is real — a correct alternative implementation under different names would fail these tests. There is no `__getattr__` magic, no re-export rescuing it.
>
> The **one FLEXIBLE case** (`matplotlib-25027`) is a partial reprieve: the Python class can be named anything, but the warning message text the implementation emits must literally contain the string `"Setting a PolyQuadMesh"`. So the symbol name doesn't bind, but a separate string-content constraint does.

This refines the headline number: **10 of 160 feature candidates (6.25%) require the LLM to either guess the gold author's symbol name or read the hidden test**, and the issue text supplies the names in only ~3 of those 10 cases.

## What I am still uncertain about

- My 160 ≠ the paper's 167. The deltas could go either way (false positives in my keyword set, or features the paper labelled that I missed). The shapes of the patterns should generalise; the exact counts shouldn't be quoted to the unit.
- I did not check the **non-Feature** instances for Stage III leakage. There may well be bug-fix-tagged instances where the gold fix introduces a new helper that a test references. The 10 / 2,294 figure (0.44%) is a lower bound based on Feature-tagged candidates only.
