# SWE-bench methodology (paper notes)

Notes on Jimenez et al., "SWE-bench: Can Language Models Resolve Real-World GitHub Issues?", ICLR 2024 (arXiv:2310.06770). Pulled from §2 (main text) and Appendices A–D.

## §2.1 — 3-stage construction funnel

A 3-stage filter turning ~93K PRs into 2,294 task instances. Per-stage yields in Table 10.

### Stage I — Repo selection & data scraping

- Source pool: top 5,000 most-downloaded PyPI packages (Aug 2023, hugovk/top-pypi-packages).
- Took the **top 100**, kept those with permissive licenses.
- Scraped *all* PRs via the GitHub API → ~90K PRs across 12 repos.
- Rationale for popular repos: "tend to be better maintained, have clear contributor guidelines, and have better test coverage."

### Stage II — Attribute filtering

A PR becomes a candidate iff:
1. status = **Merged**
2. it **resolves an issue** (scan title/body/commit messages for `closes`/`fixes`/`resolves #N` patterns; crawl those issues to populate `issue_numbers` and `problem_statement`)
3. it **introduces ≥1 new test** (PR edits a file path containing a testing keyword like `test` / `testing`)

### Stage III — Execution-based validation

For each candidate:
1. Build a **per-`version` conda env**. Executable contexts inferred from the README/CONTRIBUTING for the *latest* task instance per version (compromise between per-instance laboriousness and per-repo coarseness).
2. Reset to `base_commit`, run install command.
3. Apply **test patch only** (T) → `log_pre`.
4. Apply **solution patch** (δ) → `log_post`.
5. Per-repo regex parser converts logs to `{test_name → fail|pass}`. Require **≥1 test to flip `fail → pass`** (otherwise drop).

Additional rejection rules:
- If `log_pre` contains `ImportError` or `AttributeError` → drop (likely dependency-naming issues unrelated to the task).
- If any test in T invokes a function/class **first introduced in δ** → drop (would be unsolvable from issue text alone, justified as "an arbitrary process and usually not explicitly specified in the problem statement").
- "With moderate variation across repositories, this step generally removes half of the candidate task instances."

### Final per-repo yields (Table 10)

| repo | PRs scraped | candidates | final |
|---|---:|---:|---:|
| django | 16,914 | 2,880 | **850** |
| sympy | 11,928 | 1,897 | **386** |
| scikit-learn | 15,159 | 1,169 | **229** |
| sphinx | 4,931 | 645 | 187 |
| matplotlib | 16,545 | 1,057 | 184 |
| pytest | 5,147 | 750 | 119 |
| xarray | 3,416 | 812 | 110 |
| astropy | 9,469 | 1,016 | 95 |
| pylint | 3,848 | 787 | 57 |
| requests | 2,344 | 84 | 44 |
| seaborn | 1,004 | 203 | 22 |
| flask | 2,434 | 107 | 11 |
| **total** | **93,139** | **11,407** | **2,294** |

## §2.2 — Task formulation

- **Input**: codebase C (full repo at `base_commit`) + problem statement P (issue title + body + earlier comments, with markdown comments stripped, concatenated for multi-issue PRs).
- **Output**: a `.patch` file δ̂.
- **Evaluation**: apply δ̂ with unix `patch`, run T, declare *resolved* iff every `FAIL_TO_PASS` and every `PASS_TO_PASS` test ends in `pass`. Missing or non-`pass` → counted as fail.

## §2.3 — "Average" instance stats (Table 1, micro-averaged)

| | Mean | Max |
|---|---:|---:|
| Issue text length (words) | 195.1 | 4,477 |
| # files (non-test) | 3,010 | 5,890 |
| # lines (non-test) | 438K | 886K |
| Gold patch lines | 32.8 | 5,888 |
| Gold patch # files | 1.7 | 31 |
| Gold patch # functions | 3.0 | 36 |
| # FAIL_TO_PASS tests | 9.1 | 1,633 |
| # total tests | 120.8 | 9,459 |

- **40%** of instances have ≥2 fail-to-pass tests; **median 51 P2P** tests per instance.
- Median problem description **140 words**; median codebase ~1,900 files / 400K lines; median solution edits a single function with ~15 lines changed; verified by 1 F2P test + 51 P2P tests.

## Appendix A.2 — Task instance schema (Table 9)

Every dataset row carries:
- `base_commit` — commit ID the original PR is applied on top of
- `created_at` — datetime when PR was first created
- `hints_text` — natural language suggestions on how to solve (issue comments before PR's first commit)
- `instance_id` — unique ID `<repo>__<pull_number>`
- `issue_numbers` — list of issue numbers the PR resolves
- `patch` — `.patch`-format reference solution δ
- `problem_statement` — natural language description of the issue
- `pull_number` — int
- `test_patch` — `.patch`-format unseen tests T
- `version` — release version string for `repo`
- `repo` — `owner/name`
- `FAIL_TO_PASS` — list of tests that flip from fail → pass
- `PASS_TO_PASS` — list of tests that pass before AND after δ
- `env_install_commit` — base commit for installing dependencies

Notes:
- `hints_text` is **not used** by default eval — left as a future-research signal.
- Codebase content is NOT stored. You reconstruct C from `repo` + `base_commit` against the **mirror repos** maintained under the SWE-bench GitHub org. Mirror naming: `owner__name` (`/` → `__`). Mirrors retain commit history/branches/tags, drop stars/issues/PRs.
- `patch` and `test_patch` are derived by splitting the original PR diff: hunks whose file path matches a testing keyword go into T, the rest into δ.

## Appendix A.4 — Evaluation procedure (per prediction δ̂)

1. Reset working tree to `base_commit`.
2. Activate the executable context for that `version`.
3. Run install command (instantiates C).
4. Apply test patch T.
5. Apply prediction δ̂.
6. **If step 5 fails**: attempt automatic repair — strip unnecessary context lines, recompute hunk headers; if still fails → **score = 0**.
7. Run testing script → `log_δ̂`. Convert via the repo-specific parser.

`log_δ̂` is compared to `FAIL_TO_PASS` ∪ `PASS_TO_PASS`. All must end up `pass`; missing or non-`pass` = fail; one fail anywhere → unresolved.

> The local harness implements step 6 as the `GIT_APPLY_CMDS` cascade in `run_evaluation.py:64-68` (try `git apply` → `git apply --reject` → `patch --fuzz=5`). Functionally similar in spirit.

## Appendix C.5 — 6-outcome decomposition (Table 22)

When a patch *applies* but binary "resolved" ignores partial signal, instances fall into:

| | All F2P pass | Partial F2P | No F2P |
|---|---|---|---|
| **All P2P pass** | Resolved ✅ | Partially Resolved | **No-Op** |
| **Partial P2P** | Breaking Resolved | Work in Progress | Regression |
| **No P2P** | Breaking Resolved | Work in Progress | **Regression** ❌ |

Definitions:
- **Resolved** — all F2P pass AND all P2P pass (the only category counted as solved by the headline metric).
- **Breaking Resolved** — fixes the bug but breaks unrelated existing behavior.
- **Partially Resolved** — partial F2P, all P2P intact.
- **Work in Progress** — partial F2P, partial P2P.
- **No-Op** — no F2P pass, all P2P pass — patch applies but doesn't fix anything.
- **Regression** — no F2P pass AND P2P broken — actively makes things worse.

Claude 2 / oracle retrieval breakdown (Table 23): of 1,078 patches that *applied*, only 110 Resolved, **471 No-Op, 436 Regression**. Translation: even when a model's patch is syntactically applicable, ~84% don't fix a single F2P test, and ~40% actively break P2P tests.

## Headline numbers from the paper

- **Original SWE-bench**: best published result is **Claude 2 @ 1.96% resolved** with BM25-13k retrieval (Table 5).
- With **"oracle" retrieval** (only the files the gold patch edited): Claude 2 → **4.80%** (Table 18). Claude 3 Opus → 3.79% / 4.33% on full / Lite (Table 5).
- **"Oracle-collapsed"** ablation (only ±15 lines around gold edits): Claude 2 → 5.93%, GPT-4 → 3.40%, Claude 3 Opus → 9.39% (Table 6). Confirms localization is the bottleneck.
- Performance does **not** correlate with PR creation date (Table 7) — argues against pretraining memorization.
- Models generate much shorter, narrower patches than gold: avg ~30 lines vs gold ~74; rarely edit more than one file (Table 24).

## Auxiliary datasets defined in the paper

- **Dev set** (Appendix A.6): 225 instances from **6 different** repos (marshmallow, astroid, pydicom, pvlib, pyvista, sqlfluff), all PRs after 2019-01-01. Disjoint from eval — for hyperparameter tuning.
- **SWE-bench-train**: 19,000 non-testing task instances from **37 additional** repos (disjoint from eval repos). Used to fine-tune SWE-Llama 7b/13b: LoRA r=16, α=16, lr=6e-4, 4 epochs, drops sequences >30K tokens (10K effective training instances).
- **SWE-bench Lite** (§2.4 + Appendix A.7): 300 instances "more self-contained, focus on functional bug fixes", covers 11/12 repos. Note: the v3 PDF truncates Appendix A.7, so precise Lite filtering criteria aren't in the paper text. Local `docs/guides/datasets.md` lists Lite as **534 instances** (likely test+dev) — cross-check before quoting numbers.

## Construction details worth knowing for harness work

- **Tests-invoking-new-functions are excluded** at validation time. Justification (A.3): unsolvable from issue text alone.
- **`ImportError`/`AttributeError` in `log_pre`** indicates dependency naming errors → instance dropped.
- **Mirror naming convention**: `owner__name` under SWE-bench GitHub org.
- **Per-version (not per-instance) executable contexts**: trade-off between manual effort and install-time success.
- **Issue category breakdown** (Table 13, of 2,289 issue tags): 442 Bug, 167 Feature, 39 Regression, 1,641 Other.
- **Repository licenses** (Table 12): all permissive — BSD-3-Clause (most), Apache-2.0, MIT, GPL-2.0, plus several Custom (matplotlib, sphinx, sympy).
