# Architecture

How the codebase is organized and what to touch when extending it.

## Top-level pillars under `swebench/`

- **`harness/`** — Docker-based evaluation engine. Entry point `python -m swebench.harness.run_evaluation`. Builds a `TestSpec` per instance, runs each instance in a container, aggregates results.
- **`collect/`** — pipeline for turning a GitHub repo into SWE-bench task instances (PR scraping → attribute filtering → execution-based validation). See `swebench/collect/README.md`.
- **`versioning/`** — tools for inferring the version of a repo at a given commit; used to map an instance to the right environment specs.
- **`inference/`** — model-side scripts (`run_api.py`, `run_llama.py`, `run_live.py`) and model-ready dataset construction (`make_datasets/`).

## Evaluation flow at a glance

1. **Dataset load** → `harness/utils.py::load_swebench_dataset` returns `SWEbenchInstance` dicts (defined in `harness/constants/__init__.py`).
2. **TestSpec construction** → `harness/test_spec/test_spec.py::make_test_spec` produces a `TestSpec` for each instance.
3. **Image build** → `harness/docker_build.py` builds the 3-tier stack (see below).
4. **Run instance** → `harness/run_evaluation.py::run_instance` starts a container, copies in the model patch, executes the eval script, captures `test_output.txt`.
5. **Grading** → `harness/grading.py` uses `harness/log_parsers/__init__.py::MAP_REPO_TO_PARSER` to compute F2P / P2P deltas → per-instance `report.json`.
6. **Aggregation** → `harness/reporting.py::make_run_report` writes the final JSON summary with `schema_version`.

Full runtime trace in [`harness.md`](harness.md).

## Per-language extension points

The harness is multi-language. Anything language- or repo-specific lives in parallel modules indexed by language (`c`, `go`, `java`, `javascript`, `php`, `python`, `ruby`, `rust`):

- **`harness/constants/<lang>.py`** — repo→version→specs maps (`MAP_REPO_VERSION_TO_SPECS`), test commands, install steps. Re-exported via `from .<lang> import *` in `harness/constants/__init__.py`, so names must not collide across languages.
- **`harness/dockerfiles/<lang>.py`** — Dockerfile templates for that language.
- **`harness/log_parsers/<lang>.py`** — functions that turn raw test output into `{test_name: TestStatus}` dicts. Registry: `MAP_REPO_TO_PARSER` in `harness/log_parsers/__init__.py`.
- **`harness/test_spec/<lang>.py`** — language-specific script generators. Only `python.py` and `javascript.py` exist as dedicated modules; other languages go through the generic path in `harness/test_spec/create_scripts.py`.

When adding support for a new repo, you'll typically touch at least the constants file and the log parser for its language.

## TestSpec — the evaluation atom

`harness/test_spec/test_spec.py::TestSpec` carries three shell scripts per instance:

- `repo_script_list` — clone + checkout the base commit
- `env_script_list` — install deps for that (repo, version)
- `eval_script_list` — apply the model patch and run F2P / P2P tests

These are constructed by `harness/test_spec/create_scripts.py`, which dispatches per-language. `make_test_spec(instance, namespace, ...)` is the canonical builder.

The same `TestSpec` is used by both the local Docker path and the Modal path.

## 3-tier Docker image cache

Built and pruned by `harness/docker_build.py`:

```
base   → OS + toolchain (per-language)
  ↓
env    → per (repo, version) — installs deps from MAP_REPO_VERSION_TO_SPECS
  ↓
instance → per task instance — clones repo, checks out base_commit
```

Build logs:
```
logs/build_images/{base,env,instances}/...
```

`--cache_level {none,base,env,instance}` decides what survives a run.

`--namespace swebench` (default) pulls prebuilt images from DockerHub; `--namespace ''` (or `none`) forces local builds — required on ARM/macOS. Cannot combine `--namespace <something>` with `--force_rebuild`.

## Modal vs. local execution

`run_evaluation.py` branches on `--modal`. The Modal path lives in `harness/modal_eval/` and reuses the same `TestSpec` abstraction; only the container runtime differs. **Keep changes to `TestSpec` and scripts language-agnostic so both paths stay in sync.**

## Re-exports and public API

Public API is re-exported from `swebench/__init__.py` — that file is the surface contract. `__version__` there is the release signal.
