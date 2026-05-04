# Harness runtime

How `python -m swebench.harness.run_evaluation` actually executes a benchmark run, traced through `swebench/harness/run_evaluation.py`.

## CLI

```bash
python -m swebench.harness.run_evaluation \
    --dataset_name <hf-dataset-or-json> \
    --predictions_path <preds.jsonl | gold> \
    --run_id <name> \
    [--max_workers N] [--timeout 1800] [--namespace swebench|''] \
    [--cache_level none|base|env|instance] [--force_rebuild] [--clean] \
    [--instance_ids ...] [--modal true] [--rewrite_reports true]
```

Wired up at `run_evaluation.py:580-677`, calls `main()`. Required flags: `--predictions_path` and `--run_id`. `--predictions_path gold` substitutes the gold patches (smoke-test mode).

Defaults worth knowing:
- `--max_workers 4`, `--timeout 1800`, `--cache_level env`, `--namespace swebench`, `--open_file_limit 4096`.

## `main()` — orchestration (`run_evaluation.py:474`)

1. **Guards Multimodal test split** (must use `sb-cli`).
2. **Loads predictions** via `get_predictions_from_file`, keys by `instance_id`. `--predictions_path gold` substitutes the gold patches.
3. **Filters the dataset** with `get_dataset_from_preds`:
   - drops instances without predictions
   - drops empty patches
   - by default skips instances whose `report.json` already exists (idempotent re-runs)
   - with `--rewrite_reports`, instead keeps only instances that have a saved `test_output.txt` and just regrades.
4. **Branches on `--modal`**:
   - Modal → `validate_modal_credentials()` then `run_instances_modal(...)` (`harness/modal_eval/`).
   - Local → raises the open-file limit (Linux only — wrapped in `if platform.system() == "Linux"`), opens `docker.from_env()` client.
5. **Builds env images** with `build_env_images(...)` — only when `namespace is None` (i.e. building locally rather than pulling) and not in rewrite mode.
6. **Runs instances** via `run_instances(...)`.
7. **Cleans images** above `--cache_level` (`clean_images`).
8. **Aggregates** via `make_run_report(...)`.

## `run_instances()` — parallel driver (`run_evaluation.py:276`)

- `make_test_spec(instance, namespace, ...)` for each instance → `TestSpec` (carries scripts and image tags).
- Checks which instance images already exist locally; reuses unless `--force_rebuild`.
- `run_threadpool(..., max_workers)` over the per-instance payloads, with a `tqdm` bar tracking `{✓, ✖, error}` under a lock.

## `run_instance()` — one task (`run_evaluation.py:71`)

For each `(test_spec, prediction)`:

1. **Resolve log dir**: `logs/run_evaluation/<run_id>/<model>/<instance_id>/`. If `report.json` already exists → return its `resolved` flag (idempotent). If `--rewrite_reports` → regrade from existing `test_output.txt` and exit.
2. **Symlink** `image_build_dir` → the instance image's build log dir (locally built images only).
3. **`build_container(...)`** (`harness/docker_build.py`) builds the instance image on top of the env image, creates the container, `container.start()`.
4. **Apply the patch**: write `pred[KEY_PREDICTION]` to `patch.diff`, copy into container, then iterate `GIT_APPLY_CMDS`:
   ```python
   GIT_APPLY_CMDS = [
       "git apply --verbose",
       "git apply --verbose --reject",
       "patch --batch --fuzz=5 -p1 -i",
   ]
   ```
   First success wins. Total failure → `EvaluationError(APPLY_PATCH_FAIL)`.
5. **Snapshot** `git diff` before eval (sanity check against state mutation).
6. **Run the eval script**: write `test_spec.eval_script` to `eval.sh`, copy to `/eval.sh`, then `exec_run_with_timeout(container, "/bin/bash /eval.sh", timeout)`. Output → `test_output.txt`. Timeout writes a marker line and raises `EvaluationError`.
7. **Snapshot** `git diff` after; log if changed.
8. **Grade** with `get_eval_report(test_spec, prediction, test_log_path, include_tests_status=True)` (`harness/grading.py`). Result dumped as `report.json`.
9. **Finally**: `cleanup_container`, optionally `remove_image` (driven by `should_remove(...)` based on `--cache_level`/`--clean`/whether image pre-existed), close logger, return `{completed, resolved}`.

## Output layout

```
logs/build_images/{base,env,instances}/...   # image build logs
logs/run_evaluation/<run_id>/<model>/<instance_id>/
    run_instance.log
    patch.diff
    eval.sh
    test_output.txt
    report.json
    image_build_dir -> ...                   # symlink (local builds only)
<model>.<run_id>.json                        # aggregate report from make_run_report
```

## Key design points

- **Idempotent**: existing `report.json` short-circuits the run; `--rewrite_reports` regrades without rerunning containers.
- **Patch application is best-effort** across three tools — failures here are reported as `APPLY_PATCH_FAIL` and counted as errors, not as unresolved. This is critical because Verified's first identified failure mode was "valid solutions get scored 0 due to patch flake" (see [`verified.md`](verified.md)).
- **Modal path** reuses the same `TestSpec` abstraction; only the runtime swap is in `harness/modal_eval/`.
- **3-tier image cache** is what makes this fast at scale; see [`architecture.md`](architecture.md) for what each tier means.

## Comparison to the paper's described evaluation procedure

The paper (Appendix A.4) describes a 7-step procedure that includes step 6: "If applying the prediction patch fails, attempt to repair it by removing unnecessary context lines and recalculating the header values." This codebase implements the *spirit* of that step as the `GIT_APPLY_CMDS` cascade (the repair *is* trying alternative patch tools rather than recomputing headers). Functionally similar.

If a regression bug ever lands here, the symptom will be valid solutions silently scoring 0.
