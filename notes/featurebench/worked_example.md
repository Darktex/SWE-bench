# Worked example: `pydata__xarray-5365` (vector cross product)

This is the canonical example we kept returning to throughout the brainstorm. It's a real Stage III leakage case from SWE-bench, dropped from Verified, and has the full divergence pressure stack (naming + signature + completeness + architecture).

The full chat history walked through this instance step by step. This file preserves that walkthrough as a reference for future Claudes.

## The instance

| Field | Value |
|---|---|
| `instance_id` | `pydata__xarray-5365` |
| Repo | `pydata/xarray` |
| Base commit | `3960ea3ba08f81d211899827612550f6ac2de804` |
| Version | `0.18` |
| Issue | https://github.com/pydata/xarray/issues/3279 |
| PR (gold) | https://github.com/pydata/xarray/pull/5365 |

### Problem statement (issue text the agent sees)

Title: **Feature request: vector cross product**

Body: requests `xarray.cross` as a wrapper of `numpy.cross`. Includes pseudocode signature `def cross(a, b, spatial_dim, output_dtype=None)` plus a short usage example. Asks whether the function should live in `xarray` namespace or elsewhere. The full text is in the SWE-bench dataset row.

### Gold implementation summary

Lives at `xarray.core.computation.cross`, re-exported from `xarray/__init__.py`.

```python
def cross(
    a: Union[DataArray, Variable],
    b: Union[DataArray, Variable],
    *,
    dim: Hashable,
) -> Union[DataArray, Variable]:
    ...
```

~200 lines. Supports vectors of size 1, 2, or 3 with auto-padding. Coord-aware alignment for size mismatches. Dask support via `apply_ufunc`. Accepts both `DataArray` and `Variable`.

### Gold tests

7 parametrised cases in `xarray/tests/test_computation.py::test_cross`. All call `xr.cross(a, b, dim=dim)`. Coverage includes 3D vectors, 2D vectors padded to 3D, `Variable` inputs, middle-dim cross, size-1 vectors with coords, size-mismatch with coords.

## Divergence pressure analysis

What an agent reading only the issue might do, vs what gold did, vs what tests require:

| Aspect | Issue says | Gold did | Tests require |
|---|---|---|---|
| Symbol name | `cross` | `cross` | `cross` |
| Param name for axis | `spatial_dim` | `dim` | `dim=` |
| Param style | positional | keyword-only | keyword call |
| Vector sizes supported | 3 only (in example) | 1, 2, 3 with padding | 2 and 3 (mixed) |
| `output_dtype` param | yes (in signature) | no | n/a |
| Input types | `DataArray` (in example) | `DataArray` + `Variable` | both |

**The naming pressure** is bounded — `cross` is the universal mathematical name. The author of the issue named it `cross` and gold respected that.

**The signature pressure** is real — `spatial_dim` (positional, in issue) ≠ `dim` (keyword-only, in gold and tests). Issue text doesn't pin which.

**The completeness pressure** is severe — gold added `Variable` support and size-1/2 padding, neither in the issue text. A faithful-to-spec agent loses tests on these.

**The architectural pressure** is moderate — a senior engineer could reasonably make `cross` a method on `DataArray` instead of a free function. Gold made it a free function (re-exported).

## Stage 1: how a competent agent might build it

Several reasonable designs, all producing similar implementations of the math but different public surfaces:

### Design A: free function, gold's signature

```python
# xarray/core/computation.py
def cross(a, b, *, dim):
    # math identical to gold
    ...

# xarray/__init__.py — adds re-export
from .core.computation import cross
__all__.append("cross")
```

**Compatibility with gold's tests**: passes most. Fails on `Variable` inputs if agent didn't think to support them. Fails on size-1/2 if agent only handled 3D.

### Design B: free function, issue's signature

```python
def cross(a, b, spatial_dim, output_dtype=None):
    # math identical
    ...
```

**Compatibility with gold's tests**: fails immediately. Tests call `cross(a, b, dim=dim)` — `cross() got an unexpected keyword argument 'dim'`.

A SWE-bench-style harness would mark this 0%. **A FeatureBench helper-driven probe** would do something else: see below.

### Design C: method on DataArray

```python
class DataArray:
    ...
    def cross(self, other, *, dim):
        ...
# No top-level xr.cross. No method on Variable.
```

**Compatibility with gold's tests**: fails immediately on `xr.cross` AttributeError. Even if the helper writes a runtime adapter that re-exports as `xarray.cross`, it still fails on `Variable` inputs because there's no `Variable.cross`.

## Eval-time: what the helper does for each design

The helper at eval time receives a probe (NL task) and the patched codebase. For each design above:

### Design A → tests pass through normal probe execution

Helper sees `xr.cross(a, b, dim=dim)`-ready API. Runs probes directly. All Tier 1 + Tier 2 probes pass. Tier 3 might catch numerical edge cases.

### Design B → helper writes throwaway runtime adapter

Probe says: *"Compute the vector cross product of [1,2,3] and [4,5,6] using this xarray library. Return as a Python list."*

Helper:
1. `dir(xarray)` — finds `cross`
2. `help(xarray.cross)` — sees signature `cross(a, b, spatial_dim, output_dtype=None)`
3. Calls `xr.cross(xr.DataArray([1,2,3]), xr.DataArray([4,5,6]), 'dim_0').tolist()`
4. Reports `[-3, 6, -3]`

Probe rule-check: matches. **Pass.** The signature divergence didn't matter — the helper adapted at runtime.

This is the central point: **API divergence on naming/signature is now a helper-side problem, not a benchmark-failure**. The helper has the test text and the agent's library; it figures out the bridge.

### Design C → helper writes harder runtime adapter

Probe with `DataArray` inputs:
1. `dir(xarray)` — no `cross` at top level
2. `dir(xr.DataArray)` — finds `cross` method
3. Calls `xr.DataArray([1,2,3]).cross(xr.DataArray([4,5,6]), dim='dim_0').tolist()`
4. Reports `[-3, 6, -3]`

**Pass** for `DataArray` inputs.

For `Variable` inputs:
1. `dir(xr.Variable)` — no `cross` method
2. Helper tries: convert Variable to DataArray, then call?
3. `xr.DataArray(xr.Variable(dims=['dim_0'], data=[1,2,3])).cross(...).values`
4. May or may not pass depending on test return-type strictness

For probes that strictly require `Variable` *output* type, **fail** — no amount of adapter-writing rescues missing semantics.

This is the case the user's intuition was tracking: legitimate-but-incomplete designs that no adapter can save. Tier 1 probes for the spec-explicit behaviours pass; Tier 3 probes for `Variable` support fail. **The agent is penalised for completeness gaps but not for architectural choices.**

> **Key insight from this walkthrough**: the unrescuable failures aren't architectural — they're **spec-coverage failures**. Gold's `Variable` support and size-1/2 padding aren't in the issue text. An agent that built faithfully to the issue fails not because it designed badly but because gold's interpretation of completeness was richer than what the issue specified. This is why FeatureBench needs a **spec-completeness gate** at construction time: tests/probes that go beyond what the issue specifies should be filtered out, or the issue should be augmented to make the completeness expectation explicit. See [`rationale.md`](rationale.md) §"Spec-completeness gate".

## Concrete probe bank for this instance

Below is an example probe bank designed during the brainstorm. Eight probes spanning all three tiers, illustrating the authoring style.

### Tier 1 — Behavioural

```
### P1: basic 3D cross product
Task: "You have access to this xarray library. Compute the vector cross
       product of [1, 2, 3] and [4, 5, 6]. Return the result as a Python list."
Check: result == [-3, 6, -3]

### P2: issue example faithfully reproduced
Task: "Create a 10×3 xarray DataArray of ones with dims=('line', 'cartesian')
       and another like it. Compute their cross product along 'cartesian'.
       Return the shape and the values of the first row as a list."
Check: shape == (10, 3), first row == [0, 0, 0]
```

### Tier 2 — Property-based

```
### P3: anti-commutativity
Task: "For 100 random pairs of 3D vectors (a, b), compute cross(a, b) and
       cross(b, a). Verify the second equals the negative of the first within
       1e-9 tolerance. Return the count of pairs satisfying this."
Check: count == 100

### P4: orthogonality
Task: "For 100 random pairs of 3D vectors (a, b), compute c = cross(a, b).
       For each pair, compute |c · a| and |c · b|. Return the maximum across
       all pairs."
Check: max <= 1e-9

### P5: right-hand basis identities
Task: "Compute cross([1,0,0], [0,1,0]), cross([0,1,0], [0,0,1]), and
       cross([0,0,1], [1,0,0]). Return the three results as a list of lists."
Check: [[0,0,1], [1,0,0], [0,1,0]]
```

### Tier 3 — Adversarial / above-gold

```
### P6: numerical stability on near-parallel vectors
Task: "Compute cross([1.0, 1e-10, 0.0], [1.0, 0.0, 0.0]). Compare the
       magnitude of the result to numpy.cross's result on identical inputs.
       Return the relative error."
Check: relative_error < 1e-6
       (Construction-time calibration: measure gold's relative error first;
        set threshold to allow gold to pass while rewarding above-gold
        numerical care.)

### P7: dask-backed large arrays
Task: "Create two dask-backed xarray DataArrays of shape (10000, 3) using
       chunks of size 1000. Compute their cross product along the size-3
       axis. Return the shape, dtype, and whether the result is dask-backed
       before calling .compute()."
Check: shape == (10000, 3), dtype matches input, result is lazy/dask-backed

### P8: mismatched-size handling — multiple valid outcomes
Task: "Try to compute the cross product of a 2-element vector [1, 2] and
       a 3-element vector [4, 5, 6] along the same dimension. The library
       may either pad with zeros and compute, or raise a meaningful
       ValueError. Report which behavior occurred and the result/exception."
Check: result == [-12, 6, -3] (pad-and-compute path)
       OR raises ValueError with message containing 'size'/'dim'/'length'
```

## What this example demonstrates

1. **API divergence is no longer fatal** — design B (wrong signature) passes via runtime helper adaptation.
2. **Spec-coverage divergence is still fatal** — design C (no Variable support) loses probes that test Variable semantics, and no adapter can rescue missing logic.
3. **Tier-2 probes are genuinely API-agnostic** — anti-commutativity holds regardless of how `cross` is exposed.
4. **Tier-3 probes can measure above-gold** — P6's threshold is calibrated to gold but rewards numerically-careful agents.
5. **Multiple-outcome probes (P8) avoid punishing legitimate design choices** — both pad-and-compute and raise-ValueError are accepted.

This is the example to show people when explaining FeatureBench. It's small enough to hold in head, real enough to be credible, and rich enough to illustrate every design decision.
