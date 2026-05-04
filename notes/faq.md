# FAQ

Source-cited answers to subtle SWE-bench questions. Every claim links to a paper section, a blog passage, or a code line. Speculative claims are explicitly flagged.

---

## Q1: How does SWE-bench actually score a prediction?

### Sources
- **Paper** §2.2 "Task Formulation" (high-level)
- **Paper** Appendix A.4 "Evaluation Procedure" + "Evaluation Metrics Calculation"
- **Code** `swebench/harness/run_evaluation.py` (orchestration)
- **Code** `swebench/harness/grading.py` (status decision)

### Step 1 — apply the patch and run tests

For each prediction δ̂, the harness performs the procedure described in **Appendix A.4** (paraphrased):

1. Reset working tree to `base_commit`.
2. Activate the executable context for that `version`.
3. Run install command (instantiates C).
4. Apply test patch T.
5. Apply prediction δ̂.
6. **If step 5 fails**: attempt automatic repair; if still fails → **score = 0**.
7. Run testing script → `log_δ̂`.

In this codebase, step 6 is implemented as the **`GIT_APPLY_CMDS` cascade** in `run_evaluation.py:64-68`:

```python
GIT_APPLY_CMDS = [
    "git apply --verbose",
    "git apply --verbose --reject",
    "patch --batch --fuzz=5 -p1 -i",
]
```

Total failure of all three → `EvaluationError(APPLY_PATCH_FAIL)` (`run_evaluation.py:180-186`), and the report is written with `patch_successfully_applied=False`, `resolved=False` (`grading.py:272-274`).

### Step 2 — parse the test log

`grading.py::get_logs_eval` (line 39) reads `test_output.txt`, sandwiched between `START_TEST_OUTPUT` and `END_TEST_OUTPUT` markers. It dispatches to a **per-repo log parser** (`MAP_REPO_TO_PARSER[repo]`, line 53) which returns a `{test_name → status}` dict.

Three failure short-circuits at lines 61-76 (return empty map, found=False):
- `APPLY_PATCH_FAIL` in log
- `RESET_FAILED` in log
- `TESTS_ERROR` or `TESTS_TIMEOUT` in log
- Markers missing (test patch didn't apply)

### Step 3 — classify each test

`grading.py:27-35` defines what counts as pass/fail per test:

```python
def test_passed(case, sm):
    return case in sm and sm[case] in [TestStatus.PASSED.value, TestStatus.XFAIL.value]

def test_failed(case, sm):
    return case not in sm or sm[case] in [TestStatus.FAILED.value, TestStatus.ERROR.value]
```

Two non-obvious details:
- **`XFAIL` counts as PASS** (line 28). pytest's "expected-to-fail" is treated as success. If a test is marked xfail and *does* fail, that's success per this scoring.
- **A test missing from the map counts as FAIL** (line 32) for normal repos. For repos in `FAIL_ONLY_REPOS` the logic flips (lines 130-137): missing = success. Cross-reference with `harness/constants/__init__.py` for the list of FAIL_ONLY repos.

### Step 4 — compute resolution status

`grading.py::get_resolution_status` (line 215):

```python
if f2p == 1 and p2p == 1:
    return ResolvedStatus.FULL.value         # → resolved = True
elif f2p < 1 and f2p > 0 and p2p == 1:
    return ResolvedStatus.PARTIAL.value      # → resolved = False
else:
    return ResolvedStatus.NO.value           # → resolved = False
```

Where `f2p` and `p2p` are the *fractions* of `FAIL_TO_PASS` / `PASS_TO_PASS` tests that ended `pass` (`compute_fail_to_pass`, `compute_pass_to_pass`, lines 194-212).

**Edge case** (lines 198-200, 208-211): if there are zero F2P or P2P tests, the metric returns `1` (not divide-by-zero). For F2P this never triggers in practice because Stage III construction requires ≥1 F2P test (paper §2.1).

**`resolved=True` requires `FULL`**, i.e. **every single F2P AND every single P2P test must end `pass`** (`grading.py:289`). This matches paper Appendix A.4: "a task is considered solved if all tests across `FAIL_TO_PASS` and `PASS_TO_PASS` pass."

### Worked example #1 — passing solve (sklearn-13328)

**Source**: Paper Appendix Table 25 (page 33-34).

- **Issue**: scikit-learn `HuberRegressor.fit()` raises TypeError when X is bool. ([linked PR](https://github.com/scikit-learn/scikit-learn/pull/13314), [linked issue](https://github.com/scikit-learn/scikit-learn/issues/13328) — note the paper labels these slightly inconsistently)
- `FAIL_TO_PASS = ["sklearn/linear_model/tests/test_huber.py::test_huber_bool"]`
- `PASS_TO_PASS = ["…test_huber_max_iter", "…test_huber_gradient", …]` (9 tests)

The paper shows two patches:
- **Gold patch**: modifies the existing `check_X_y(...)` call to add `dtype=[np.float64, np.float32]`.
- **Claude 2 patch**: adds a new helper method `_validate_data` and calls it before `check_X_y`.

Both patches end up converting bool → float before `check_X_y` is reached, so `HuberRegressor().fit(X_bool, y)` no longer raises. The Appendix F discussion (page 34) confirms: **"While it passes the tests, this fix could be more efficient and potentially introduces stylistic and organizational inconsistencies."** Both F2P (1/1) and P2P (9/9) end `pass` → `f2p=1, p2p=1` → `FULL` → `resolved=True`.

### Worked example #2 — guaranteed failure regardless of solution quality (sklearn-14520)

**Source**: OpenAI Verified blog post (the canonical illustration of why Verified exists).

- **Issue text** (full quote from the blog): *"Copy param ignored in TfidfVectorizer ... that parameter is not used later in the method ... Is there anything I am missing?"* — purely a question/observation. Does not specify behavior to implement.
- **F2P test** (from the blog):
  ```python
  def test_tfidf_vectorizer_deprecationwarning():
      msg = ("'copy' param is unused and has been deprecated since "
             "version 0.22. Backward compatibility for 'copy' will "
             "be removed in 0.24.")
      with pytest.warns(DeprecationWarning, match=msg):
          tv = TfidfVectorizer()
          ...
          tv.transform(train_data, copy=True)
  ```

For `f2p` to equal 1 the model must:
1. Realize the fix is to *deprecate* the parameter (not implement it).
2. Match the **exact deprecation message string** that was settled on in the PR discussion the model never sees.

The blog calls this *"nearly impossible for an agent to solve"*. Quoted directly: **"This test explicitly checks that the solution must raise a DeprecationWarning whenever the copy parameter is used, although the original problem statement in the issue text above does not convey this requirement."** This is exactly the failure mode SWE-bench Verified was created to remove (see [`verified.md`](verified.md)).

### Per-instance output of the scoring step

`get_eval_report` returns a dict at `grading.py:253-261`:

```python
{
  instance_id: {
    "patch_is_None": bool,
    "patch_exists": bool,
    "patch_successfully_applied": bool,
    "resolved": bool,                 # ← THIS is what the headline metric counts
    "tests_status": {                 # diagnostic, not scoring
      FAIL_TO_PASS: {"success": [...], "failure": [...]},
      PASS_TO_PASS: {"success": [...], "failure": [...]},
      FAIL_TO_FAIL: {...},
      PASS_TO_FAIL: {...},
    }
  }
}
```

This is binary at the leaf. Only `resolved` feeds the headline metric.

### Aggregation across the dataset

`reporting.py::make_run_report` walks every instance in `full_dataset` and bins it into one of five disjoint sets (lines 39-87):

```python
resolved_ids       # report[instance_id]["resolved"] == True       (lines 77-79)
unresolved_ids     # report[instance_id]["resolved"] == False      (lines 80-81)
error_ids          # no report file / empty / invalid JSON         (lines 82-87)
empty_patch_ids    # prediction is "" or None                       (lines 58-60)
incomplete_ids     # instance_id not in predictions at all          (lines 53-56)
```

The output JSON `<model>.<run_id>.json` (lines 127-143) writes counts and ID lists, no derived percentage:

```json
{
  "total_instances": 500,
  "submitted_instances": 500,
  "completed_instances": 498,
  "resolved_instances": 166,
  "unresolved_instances": 332,
  "empty_patch_instances": 0,
  "error_instances": 2,
  "resolved_ids": [...],
  "unresolved_ids": [...],
  ...,
  "schema_version": 2
}
```

There is **no fractional credit anywhere in the aggregation**. The local harness doesn't even compute "% Resolved" — the leaderboard / downstream consumer divides `resolved_instances / total_instances`.

### Score granularity = 1 / N

| Dataset | N | one-instance impact on % Resolved |
|---|---:|---:|
| SWE-bench (full) | 2,294 | ≈ 0.044 pp |
| SWE-bench Verified | 500 | **0.2 pp** |
| SWE-bench Lite | 300 | ≈ 0.333 pp |
| SWE-bench Multilingual | 300 | ≈ 0.333 pp |

Matches paper §2.2 verbatim: *"The metric for our benchmark is the percentage of task instances that are resolved."*

### Things sometimes confused with partial credit (none enter the headline)

1. **% Apply** (paper Table 5, second column). Tracks whether the patch was syntactically valid enough to apply at all, regardless of test outcome. E.g. GPT-4-turbo on full SWE-bench: **26.90% Apply, 1.31% Resolved**. Stored per-instance as `patch_successfully_applied` (`grading.py:259`), but `reporting.py` doesn't aggregate it — consumers read the per-instance reports directly.

2. **Per-test pass fractions** (`compute_fail_to_pass`, `compute_pass_to_pass`, `grading.py:194-212`). These compute fractions internally — but they immediately get thresholded into `FULL`/`PARTIAL`/`NO` (lines 215-232), and only `FULL` produces `resolved=True`. The fractions are diagnostic, not scoring.

3. **6-outcome decomposition** (paper Appendix C.5, Table 22 — Resolved / Breaking Resolved / Partially Resolved / Work in Progress / No-Op / Regression). Used for failure-mode analysis in the paper, not part of the headline metric. The local harness doesn't compute these labels — only `resolved` (boolean) lands in the report.

---

## Q2: If tests reference a class/function in the solution, and the LLM names it differently, how is that resolved?

> The user's hypothetical: *"if the issue was about 'add a new tokenizer to hf transformers', this will come with tests. These tests will be bolted on top of a certain class, and that class will have an arbitrary name. If you do not expose these tests to the LLM, it may make a great implementation under another class name and fail them."*

### Direct answer: such instances are filtered out at construction time

**Source**: Paper §2.1 (Stage III, Execution-based filtering) and Appendix A.3.

Quoted directly from §2.1:

> *"Lastly, we exclude task instances with tests that invoke newly created functions or classes first introduced in the solution δ. Since naming such constructs is typically an arbitrary process and usually not explicitly specified in the problem statement, resolving tests such as these may be an impossible task even for human developers."*

So the user's exact hypothetical — a PR adds a new class, the test references that new class by name — would be **dropped from the candidate pool** before the dataset is finalized. The benchmark sidesteps the arbitrariness rather than trying to handle it.

The paper does **not** describe the precise mechanism for detecting "newly created functions or classes first introduced in δ". I have not audited the construction code in `swebench/collect/` to verify how this filter is implemented in practice.

### What does survive the filter?

Issue category breakdown — **Table 13, Appendix A.5** (paper):

| Category | Count |
|---|---:|
| Bug | 442 |
| Feature | 167 |
| Regression | 39 |
| Other | 1,641 |

So **167 instances are tagged "Feature"** and did pass the filter.

### How do the 167 Features survive Stage III? — Investigation, May 2026

I sampled six "Add support for X"-style instances directly from the test split via `datasets.load_dataset('SWE-bench/SWE-bench')` and read each one's `test_patch` and `patch` fields end-to-end. **A clear pattern emerges**: in every case, the new functionality is reachable through an existing public surface, so the test never has to reference a name newly introduced in δ.

The four design patterns I observed:

#### Pattern 1 — New keyword argument on an existing function/class

The test calls the existing public symbol and passes the new argument. Stage III is satisfied because the symbol is not new.

**`django__django-14182`** — *"Add support for precision argument to Round"*
- Gold patch (`django/db/models/functions/math.py`) modifies the existing `Round` class to accept `precision=0`.
- Test (`tests/db_functions/math/test_round.py`) calls `Round('normal', 5)` — the test references `Round` (existing) and `Pi` (existing import). No new symbol referenced.
- F2P: `test_decimal_with_precision`, `test_float_with_precision`, etc. (5 tests).

**`django__django-11991`** — *"Add support for adding non-key columns to indexes"*
- Gold patch adds `include` parameter to existing `UniqueConstraint`.
- Test instantiates `models.UniqueConstraint(fields=[...], name=..., include=['baz_1'])` — uses existing class with new kwarg.

#### Pattern 2 — New string key in an existing registry / new hook name

The new "symbol" is just a string, not a Python identifier. Tests reference it as a string literal.

**`astropy__astropy-14938`** — *"Add registration label 'ascii.latex' to Cosmology IO"*
- Gold patch (`astropy/cosmology/io/latex.py`) calls `readwrite_registry.register_writer("ascii.latex", Cosmology, write_latex)` — registers a new format string against existing `write_latex`.
- Test uses `@pytest.mark.parametrize("format", ["latex", "ascii.latex"])` and calls `write(fp, format=format)`. The "new symbol" is the literal `"ascii.latex"` — a string, not an identifier.
- F2P: 104 parametrized tests, all named `test_*[...-ascii.latex]`.

**`django__django-13230`** — *"Add support for `item_comments` to syndication framework"*
- Gold patch adds one line to existing `get_feed`: `comments=self._get_dynamic_attr('item_comments', item)`. The "new symbol" is the string hook name `'item_comments'`.
- Test patch defines `def item_comments(self, item)` *in the test fixture itself* (`tests/syndication_tests/feeds.py`) — the test author added the hook implementation. The Django-side test only asserts the resulting RSS XML contains a `<comments>` element.
- The F2P test (`test_rss2_feed`) checks XML output structure, not Python symbols.

#### Pattern 3 — New environment variable / config flag

The new "symbol" is a string read from `os.environ` or a settings dict. Tests set the env var and call existing APIs.

**`django__django-12172`** — *"Add ability to override 'async unsafe' checks"*
- Gold patch adds `if not os.environ.get('DJANGO_ALLOW_ASYNC_UNSAFE'):` to the existing `async_unsafe` decorator.
- Test (`tests/async/tests.py`) decorates with `@mock.patch.dict(os.environ, {'DJANGO_ALLOW_ASYNC_UNSAFE': 'true'})` and calls `self.dangerous_method()` (existing). No new Python symbols.

#### Pattern 4 — New property/method on an existing public class

The new method is added to a class the test already instantiates; tests access via the existing class instance, never importing the new symbol directly.

**`django__django-11564`** — *"Add support for SCRIPT_NAME in STATIC_URL/MEDIA_URL"*
- Gold patch adds private helper `LazySettings._add_script_prefix` and two new properties `STATIC_URL` and `MEDIA_URL` on `LazySettings`.
- Test (`tests/settings_tests/tests.py::MediaURLStaticURLPrefixTest`) calls `getattr(settings, 'MEDIA_URL')` — accesses the new property via the existing `settings` object using `getattr` with a string. The test never references `_add_script_prefix` by name.
- Imports: `from django.urls import clear_script_prefix, set_script_prefix` — both pre-existing.

#### Why this works at all — the Python-level mechanism

The escape valve is that Python features make it possible to add behavior to a codebase **without introducing a new top-level identifier that test code must import by name**:

| Mechanism | New identifier the test must import? |
|---|---|
| New kwarg on existing function | No — test calls existing function |
| New string key in registry | No — test references the string literal |
| New env var / setting | No — test sets a string in `os.environ` / settings |
| New property/method on existing class | No — test calls `instance.attr` or `getattr(instance, 'attr')` |
| **New top-level class or function** | **Yes — Stage III filter would drop this** |

The user's hypothetical *"add a new tokenizer class"* fits the bottom row: a real new class with an arbitrary name `NewTokenizerClass`, which a test would `from transformers.models.new_tokenizer import NewTokenizerClass` and then `NewTokenizerClass()`. That's exactly the pattern Stage III filters out.

#### Where the filter actually lives

`grep`ing `swebench/collect/` returns **no implementation** of the "tests reference symbols from δ" filter. The collection code in this repo (`build_dataset.py`, `print_pulls.py`, `get_tasks_pipeline.py`) only does PR scraping and metadata extraction. The execution-based validation described in Appendix A.3 — including this filter — was applied **offline by the paper authors before the dataset was published**; it is not reproducible from this repo's collection scripts.

This means: when *adding new repos* to SWE-bench, you would need to apply this filter manually. There's no automated tool here to do it.

### Concrete example showing arbitrary naming is OK *as long as the public API surface is preserved*

**Source**: Paper Appendix Table 25 + Appendix F discussion (page 33-34). Same example as Q1.

Instance `scikit-learn__scikit-learn-13328` (PR [#13314](https://github.com/scikit-learn/scikit-learn/pull/13314), issue [#13328](https://github.com/scikit-learn/scikit-learn/issues/13328)):

| | Gold patch | Claude 2 patch |
|---|---|---|
| Approach | Modify existing `check_X_y(...)` call to add `dtype=[np.float64, np.float32]` | Add a brand-new helper method `_validate_data` on `HuberRegressor` and call it before `check_X_y` |
| New symbols introduced | None (modified call site only) | New method `_validate_data` |
| F2P test | `test_huber_bool` | `test_huber_bool` |
| Test references the new symbol? | N/A | **No** — the test just calls `HuberRegressor().fit(X_bool, y)` (the public API) |
| Result | Resolved | Resolved (per Appendix F: *"While it passes the tests, this fix could be more efficient..."*) |

This is *direct evidence* that an arbitrary internal name (`_validate_data`) introduced by the model does **not** prevent scoring as resolved, **because the F2P test exercises the public API surface (`HuberRegressor.fit`) rather than the internal helper**. The test was written by the original PR author against the existing public API, not the new internals.

I want to be precise: **I am inferring "the test exercises the public API" from the patch + test name in the paper**, not from reading scikit-learn's `test_huber.py` directly. I don't have a way to retrieve the test source from this environment, and I'm not going to invent its body.

### Concrete example #2 — bug fix on existing API surface (matplotlib-24362)

**Source**: Paper Appendix Table 26 (page 35).

Instance `matplotlib__matplotlib-24362` (PR [#24362](https://github.com/matplotlib/matplotlib/pull/24362), issue [#24349](https://github.com/matplotlib/matplotlib/issues/24349)).

- **Issue**: `[Bug]: sharex and sharey don't accept 0 and 1 as bool values`
- **Fix**: extend the `isinstance(sharex, bool)` check to also accept `sharex == 0` / `sharex == 1`.
- **Where**: existing `GridSpecBase` class in `lib/matplotlib/gridspec.py`. No new symbols.
- The model patch and gold patch both modify the existing isinstance check on the existing class. Both pass the F2P test for the same reason — the test exercises the existing `plt.subplots(...)` API, not new internals.

This is a "behavior modification on existing code path" pattern, which is by far the dominant pattern in SWE-bench based on the issue tag distribution above.

### Summary of certainty

| Claim | Confidence | Source |
|---|---|---|
| Tasks where T references new symbols from δ are filtered out at construction | **High** | Paper §2.1 + A.3, direct quote |
| The benchmark is dominated by bug fixes (442) over features (167) | **High** | Paper Table 13 |
| In sklearn-13328, the model named a new helper differently from gold and still scored resolved | **High** | Paper Appendix Table 25 + page 34 discussion, direct quote |
| F2P tests typically exercise public APIs rather than new internal symbols | **High** | Confirmed by reading 6 Feature-tagged instances (django-11564, 11991, 12172, 13230, 14182; astropy-14938) plus sklearn-13328 and matplotlib-24362. All routed through existing public surfaces. |
| Surviving Features fall into 4 patterns: new kwarg, new string key, new env var, new method on existing class | **High** | Each pattern has at least one verified example above. |
| The Stage III filter is implemented in `swebench/collect/` | **No — it's not** | `grep`ing the collection code returns nothing for this filter; the construction-time validation appears to have been done offline by the paper authors and only the final dataset was published. |
| Zero leakage of "tests reference new δ symbols" instances in the published 2,294 | **Unknown** | Would require sampling more broadly or finding instances where the test fails on a syntactically-correct alternative implementation. |
