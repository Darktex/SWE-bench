# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

SWE-bench is a benchmark for evaluating LMs on real GitHub issues. The package (`swebench`, requires Python ≥3.10) provides a Docker-based evaluation harness, a data-collection pipeline, and inference utilities. Docker is a hard runtime dependency for evaluation.

## Common commands

```bash
# install (editable)
pip install -e .
# with extras: pip install -e ".[test,inference,datasets,docs]"

# tests (CI runs `pytest --exitfirst --cov`)
pytest                              # full suite
pytest tests/test_evaluation.py     # one file (note: needs Docker)
pytest tests/test_evaluation.py::test_make_run_report

# smoke-test harness against gold patches
python -m swebench.harness.run_evaluation \
    --predictions_path gold \
    --max_workers 1 \
    --instance_ids sympy__sympy-20590 \
    --run_id validate-gold

# real eval against a predictions file
python -m swebench.harness.run_evaluation \
    --dataset_name princeton-nlp/SWE-bench_Verified \
    --predictions_path <preds.jsonl> \
    --max_workers <n> \
    --run_id <name>

# docs
mkdocs serve
```

> Add `--namespace ''` on ARM/macOS to build images locally instead of pulling from DockerHub.
> Add `--modal true` to run on Modal instead of locally.

## Repo layout

The package lives under `swebench/`:
- `harness/` — Docker-based evaluation engine (the part you'll touch most)
- `collect/` — pipeline that turns a GitHub repo into SWE-bench task instances
- `versioning/` — infers a repo's version at a given commit
- `inference/` — runs models against instances + builds model-ready datasets

## Detailed notes (read on demand)

These are reference docs in `notes/`. Load only the relevant file when you need it — they're complete enough that you don't need to re-read source/papers/posts.

| File | What it covers |
|------|----------------|
| [`notes/architecture.md`](notes/architecture.md) | Per-language extension points (parallel `constants/`/`dockerfiles/`/`log_parsers/`/`test_spec/` modules), where to plug in new repos, the 3-tier image cache, `TestSpec` |
| [`notes/harness.md`](notes/harness.md) | End-to-end runtime: CLI flags → `main()` → `run_instances()` → `run_instance()` → grading → reporting. The `GIT_APPLY_CMDS` cascade. Output layout. Modal vs local. |
| [`notes/methodology.md`](notes/methodology.md) | The SWE-bench paper (Jimenez et al., ICLR 2024) — 3-stage construction funnel, task formulation, evaluation semantics, 6-outcome decomposition, all numbers/tables, dev set, train set, Lite |
| [`notes/verified.md`](notes/verified.md) | SWE-bench Verified (Chowdhury et al., OpenAI Preparedness, Aug 2024) — motivation, annotation rubric, filtering rule, sampling, performance, the `difficulty` field |
| [`notes/faq.md`](notes/faq.md) | Source-cited Q&A on tricky details: how scoring actually works (`grading.py` walkthrough); how the benchmark handles tests that reference new symbols (Stage III filter); worked examples |
| [`notes/feature_analysis/report.md`](notes/feature_analysis/report.md) | Statistical analysis of all ~160 Feature-tagged instances: pattern distribution, Stage III leakage audit (11 instances), cross-check against Verified (caught 100%) |
| [`notes/featurebench/`](notes/featurebench/README.md) | Design doc for FeatureBench — the user's proposed Tau-bench-style benchmark targeting API-design ability on instances SWE-bench/Verified deliberately exclude. See its [`README.md`](notes/featurebench/README.md) for navigation. |

## Conventions worth knowing

- Public API is re-exported from `swebench/__init__.py`; bumping `__version__` there is the release signal.
- `harness/constants/__init__.py` uses `from .<lang> import *`, so names must not collide across language modules.
- Python ≥3.10 syntax is fine (the package uses `from __future__ import annotations` and `X | Y` types).
- Tests under `tests/` are unit-level and mostly avoid network/Docker; `tests/test_evaluation.py` is the exception (it calls `docker.from_env()`).
