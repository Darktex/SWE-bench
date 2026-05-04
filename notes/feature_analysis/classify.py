"""
Classify SWE-bench Feature-tagged instances by how the gold patch survives Stage III.

Stage III filter (paper §2.1, Appendix A.3): excludes instances where the test patch
references symbols (functions/classes) first introduced in the solution patch.

We classify each gold patch into one or more of these patterns:
  P1_NEW_KWARG     - new kwarg added to existing function/method signature
  P2_REGISTRY_KEY  - new string key registered (register_writer, etc.)
  P3_ENV_VAR       - new os.environ-driven flag
  P4_NEW_METHOD    - new def/@property added INSIDE an existing class body
  P5_NEW_TOPLEVEL_FN     - new top-level def at module level (Stage III risk)
  P6_NEW_TOPLEVEL_CLASS  - new top-level class (Stage III risk)
  P7_LINE_EDIT_ONLY      - only modifies existing lines, no new defs/classes
  P_UNCLASSIFIED         - no pattern matched

For instances flagged with P5/P6 (potential Stage III leakage), we cross-check
whether the test_patch references the new symbols by name.
"""

from __future__ import annotations
import re
import json
from collections import Counter, defaultdict
from datasets import load_dataset


# ---------------- Feature-set detection ----------------

# Title-line keywords. We scan the FIRST line of the problem_statement.
FEATURE_TITLE_RE = re.compile(
    r"""
    ^(?:\[(?:Feature|ENH|RFC|Enhancement|MNT|Proposal)\]) |
    \b(?:Feature\srequest|Feature\sproposal|Enhancement\srequest|RFC)\b |
    ^Add\s(?:support|ability|option|method|class|new|the\s|an?\s) |
    ^Allow\s(?:user|users|to\s|for\s|the\s|setting|specifying) |
    ^Implement\b |
    ^Support\s(?:for\s)?[A-Z] |
    ^Provide\s(?:a\s|an\s|the\s)? |
    ^Make\s(?:it\spossible|.*possible|.*configurable) |
    ^Expose\s |
    ^Enable\s(?:user|users|the\s|configurable|support) |
    ^Introduce\s
    """,
    re.IGNORECASE | re.VERBOSE,
)

# Body keywords (looser — used as secondary signal)
FEATURE_BODY_RE = re.compile(
    r"\b(?:feature\s+request|enhancement|new\s+feature|RFC:|proposal)\b",
    re.IGNORECASE,
)


def is_feature_candidate(problem_statement: str) -> bool:
    if not problem_statement:
        return False
    title = problem_statement.split("\n", 1)[0]
    if FEATURE_TITLE_RE.search(title):
        return True
    # body match without title match → require it appear within first 500 chars
    head = problem_statement[:500]
    return bool(FEATURE_BODY_RE.search(head))


# ---------------- Patch parsing helpers ----------------

# Extract the lines added (start with '+' but not '+++') from a unified diff
def added_lines(patch: str) -> list[str]:
    out = []
    for line in patch.splitlines():
        if line.startswith("+++"):
            continue
        if line.startswith("+"):
            out.append(line[1:])
    return out


def removed_lines(patch: str) -> list[str]:
    out = []
    for line in patch.splitlines():
        if line.startswith("---"):
            continue
        if line.startswith("-"):
            out.append(line[1:])
    return out


def existing_symbols_pre_patch(patch: str) -> tuple[set[str], set[str]]:
    """Symbols that existed BEFORE the patch — i.e. appear on '-' lines as def/class declarations."""
    fns, classes = set(), set()
    for line in removed_lines(patch):
        m = TOPLEVEL_DEF_RE.match(line)
        if m:
            fns.add(m.group(1))
        m = TOPLEVEL_CLASS_RE.match(line)
        if m:
            classes.add(m.group(1))
    return fns, classes


# ---- Pattern detectors (operate on gold patch added lines) ----

# Top-level def: line begins (after '+') at column 0 with `def name(`
TOPLEVEL_DEF_RE = re.compile(r"^def\s+([A-Za-z_][A-Za-z_0-9]*)\s*\(")
# Top-level class: similarly
TOPLEVEL_CLASS_RE = re.compile(r"^class\s+([A-Za-z_][A-Za-z_0-9]*)\b")
# Method def: indented def
METHOD_DEF_RE = re.compile(r"^(\s+)def\s+([A-Za-z_][A-Za-z_0-9]*)\s*\(")
# Property method: a line like `    @property` immediately followed by a def
PROPERTY_LINE_RE = re.compile(r"^\s+@(?:property|cached_property|classmethod|staticmethod)\b")

# Registry-style writer/reader/handler registration with string literal as key
REGISTRY_REGISTER_RE = re.compile(
    r"""
    \.register(?:_[a-z_]+)?\s*\(\s*
    ['"][^'"]+['"]
    """,
    re.VERBOSE,
)
# Other registry signals
REGISTRY_DECORATOR_RE = re.compile(
    r"@(?:[a-zA-Z_][a-zA-Z_0-9]*\.)*register(?:_[a-z_]+)?\s*\(\s*['\"][^'\"]+['\"]"
)

ENV_VAR_RE = re.compile(r"os\.environ(?:\.get|\[)")

# kwarg detection: in added lines, look for a function signature with default value(s).
# Heuristic: `def NAME(...=...):` or `def NAME(...,kwarg=...):`
KWARG_SIG_RE = re.compile(
    r"def\s+[A-Za-z_][A-Za-z_0-9]*\s*\([^)]*=[^)]*\):"
)


def classify_patch(patch: str) -> dict:
    """Return dict of pattern flags + extracted symbol names.

    Crucially, a top-level `def X` / `class X` is only counted as NEW if `X`
    does not also appear on a `-` line (which would indicate signature change,
    not addition).
    """
    lines = added_lines(patch)
    pre_fns, pre_classes = existing_symbols_pre_patch(patch)

    # We need to track: what is "new" vs "modified" symbol?
    # Heuristic: a top-level def/class line in the added lines is NEW only if
    # the function/class didn't exist already. Without parsing the full file,
    # we approximate: top-level def/class in added lines = NEW symbol.
    # (Imperfect but reasonable for the dominant signal.)

    new_top_fns = []
    new_top_classes = []
    new_methods = []
    has_property = False
    has_registry = False
    has_env_var = False
    has_kwarg_sig = False
    has_any_addition = bool(lines)
    only_line_edits = True  # flips to False if we see a def/class addition

    prev_was_property_decorator = False

    for line in lines:
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        if PROPERTY_LINE_RE.match(line):
            prev_was_property_decorator = True
            has_property = True
            continue
        m_top_fn = TOPLEVEL_DEF_RE.match(line)
        m_top_cls = TOPLEVEL_CLASS_RE.match(line)
        m_meth = METHOD_DEF_RE.match(line)
        if m_top_fn:
            name = m_top_fn.group(1)
            if name not in pre_fns:  # truly new, not signature change
                new_top_fns.append(name)
                only_line_edits = False
        elif m_top_cls:
            name = m_top_cls.group(1)
            if name not in pre_classes:
                new_top_classes.append(name)
                only_line_edits = False
        elif m_meth:
            new_methods.append(m_meth.group(2))
            only_line_edits = False
        prev_was_property_decorator = False

        if REGISTRY_REGISTER_RE.search(line) or REGISTRY_DECORATOR_RE.search(line):
            has_registry = True
        if ENV_VAR_RE.search(line):
            has_env_var = True
        if KWARG_SIG_RE.search(line):
            has_kwarg_sig = True

    return {
        "new_top_fns": new_top_fns,
        "new_top_classes": new_top_classes,
        "new_methods": new_methods,
        "has_property": has_property,
        "has_registry": has_registry,
        "has_env_var": has_env_var,
        "has_kwarg_sig": has_kwarg_sig,
        "has_any_addition": has_any_addition,
        "only_line_edits": only_line_edits,
    }


def assign_patterns(cls: dict) -> set[str]:
    """Map classifier output to one or more pattern labels."""
    patterns = set()
    if cls["has_kwarg_sig"]:
        patterns.add("P1_NEW_KWARG")
    if cls["has_registry"]:
        patterns.add("P2_REGISTRY_KEY")
    if cls["has_env_var"]:
        patterns.add("P3_ENV_VAR")
    if cls["new_methods"] or cls["has_property"]:
        patterns.add("P4_NEW_METHOD")
    if cls["new_top_fns"]:
        patterns.add("P5_NEW_TOPLEVEL_FN")
    if cls["new_top_classes"]:
        patterns.add("P6_NEW_TOPLEVEL_CLASS")
    if cls["only_line_edits"]:
        patterns.add("P7_LINE_EDIT_ONLY")
    if not patterns:
        patterns.add("P_UNCLASSIFIED")
    return patterns


# Stage III leakage check: do test_patch added lines reference any new top-level symbol by name?
def test_references_new_symbols(test_patch: str, new_symbols: list[str]) -> list[str]:
    if not new_symbols:
        return []
    test_added = "\n".join(added_lines(test_patch))
    referenced = []
    for sym in new_symbols:
        # Whole-word match
        if re.search(rf"\b{re.escape(sym)}\b", test_added):
            referenced.append(sym)
    return referenced


# ---------------- Main analysis ----------------

def main():
    print("Loading SWE-bench test split...")
    d = load_dataset("SWE-bench/SWE-bench", split="test")
    print(f"Total test instances: {len(d)}")

    candidates = [x for x in d if is_feature_candidate(x["problem_statement"])]
    print(f"Feature-keyword candidates: {len(candidates)}\n")

    pattern_counts = Counter()
    pattern_sets = Counter()  # full set as a tuple
    by_repo = defaultdict(int)
    leakage_suspects = []  # (instance_id, new_symbols, referenced_by_test)
    rows = []

    for inst in candidates:
        cls = classify_patch(inst["patch"])
        patterns = assign_patterns(cls)
        for p in patterns:
            pattern_counts[p] += 1
        pattern_sets[tuple(sorted(patterns))] += 1
        by_repo[inst["repo"]] += 1

        new_top = cls["new_top_fns"] + cls["new_top_classes"]
        leak = test_references_new_symbols(inst["test_patch"], new_top)

        rows.append({
            "instance_id": inst["instance_id"],
            "repo": inst["repo"],
            "title": inst["problem_statement"].split("\n", 1)[0][:120],
            "patterns": sorted(patterns),
            "new_top_fns": cls["new_top_fns"],
            "new_top_classes": cls["new_top_classes"],
            "n_new_methods": len(cls["new_methods"]),
            "test_references_new_top_symbols": leak,
            "n_f2p": len(eval(inst["FAIL_TO_PASS"])),
            "n_p2p": len(eval(inst["PASS_TO_PASS"])),
        })

        if leak:
            leakage_suspects.append((inst["instance_id"], new_top, leak))

    # ---- Print report ----
    print("=" * 80)
    print("PATTERN COUNTS (instances may match multiple)")
    print("=" * 80)
    total = len(candidates)
    order = [
        "P1_NEW_KWARG",
        "P2_REGISTRY_KEY",
        "P3_ENV_VAR",
        "P4_NEW_METHOD",
        "P5_NEW_TOPLEVEL_FN",
        "P6_NEW_TOPLEVEL_CLASS",
        "P7_LINE_EDIT_ONLY",
        "P_UNCLASSIFIED",
    ]
    for p in order:
        c = pattern_counts.get(p, 0)
        pct = 100 * c / total if total else 0
        print(f"  {p:30s} {c:4d}  ({pct:5.1f}%)")

    print()
    print("=" * 80)
    print("REPO DISTRIBUTION (feature-candidates)")
    print("=" * 80)
    for repo, n in sorted(by_repo.items(), key=lambda x: -x[1]):
        print(f"  {repo:35s} {n:4d}")

    print()
    print("=" * 80)
    print("STAGE III LEAKAGE SUSPECTS")
    print("(gold patch adds new top-level fn/class AND test_patch references it by name)")
    print("=" * 80)
    print(f"  Total suspects: {len(leakage_suspects)}")
    print()
    for iid, new_syms, leaked in leakage_suspects[:25]:
        print(f"  {iid}")
        print(f"     new top-level: {new_syms}")
        print(f"     referenced in test: {leaked}")

    print()
    print("=" * 80)
    print("PATTERN COMBINATIONS (top 12)")
    print("=" * 80)
    for combo, n in pattern_sets.most_common(12):
        print(f"  {n:4d}  {' + '.join(combo)}")

    # Persist full per-instance data
    out_path = "/home/davidet/SWE-bench/notes/feature_analysis/results.json"
    with open(out_path, "w") as f:
        json.dump({
            "total_features": total,
            "pattern_counts": dict(pattern_counts),
            "pattern_sets": {' + '.join(k): v for k, v in pattern_sets.items()},
            "by_repo": dict(by_repo),
            "leakage_suspect_count": len(leakage_suspects),
            "rows": rows,
        }, f, indent=2)
    print(f"\nPer-instance data written to {out_path}")


if __name__ == "__main__":
    main()
