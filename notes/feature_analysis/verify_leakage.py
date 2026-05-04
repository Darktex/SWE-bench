"""
For each Stage III leakage suspect, fetch the actual test file at the prediction-time
state (base_commit + test_patch applied) and examine HOW each leaked symbol is referenced.

Usage taxonomy:
  IMPORT_DIRECT   - `from X import SYMBOL` somewhere in the test file
  IMPORT_AS       - `from X import SYMBOL as alias`
  ATTR_ACCESS     - test does `module.SYMBOL` after `import module`
  STRING_LITERAL  - SYMBOL appears only inside string literals (parametrize, pytest.mark)
  CALL_BARE       - SYMBOL used as identifier without obvious import → STRICT name dep
  AMBIGUOUS       - couldn't determine

If a test imports the symbol directly (or accesses it as an attribute on its module),
a renamed implementation would fail unless the rename is also routed through __init__
re-exports or __getattr__.
"""

from __future__ import annotations
import json
import re
import os
import subprocess
import tempfile
from pathlib import Path

import requests
from datasets import load_dataset

with open("/home/davidet/SWE-bench/notes/feature_analysis/results.json") as f:
    data = json.load(f)

d = load_dataset("SWE-bench/SWE-bench", split="test")
by_id = {x["instance_id"]: x for x in d}

suspects = [r for r in data["rows"] if r["test_references_new_top_symbols"]]


def files_modified_by_patch(patch: str) -> list[tuple[str, str]]:
    """Return (old_path, new_path) tuples for each file in a unified diff."""
    out = []
    cur_old = None
    for line in patch.splitlines():
        if line.startswith("--- a/") or line.startswith("--- "):
            cur_old = line.split(" ", 1)[1].lstrip()
            if cur_old.startswith("a/"):
                cur_old = cur_old[2:]
        elif line.startswith("+++ b/") or line.startswith("+++ "):
            new = line.split(" ", 1)[1].lstrip()
            if new.startswith("b/"):
                new = new[2:]
            out.append((cur_old, new))
    return out


def fetch_file_at_commit(repo: str, commit: str, path: str) -> str | None:
    """Fetch via raw.githubusercontent.com."""
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
    r = requests.get(url, timeout=15)
    if r.status_code == 200:
        return r.text
    return None


def apply_patch_to_text(original: str, patch_for_file: str) -> str | None:
    """Use the system `patch` tool. Returns patched text or None if failed."""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        src.write_text(original)
        # Strip the diff header and rewrite it to match our temp file path
        rewritten = []
        for line in patch_for_file.splitlines():
            if line.startswith("--- "):
                rewritten.append("--- src")
            elif line.startswith("+++ "):
                rewritten.append("+++ src")
            else:
                rewritten.append(line)
        patch_text = "\n".join(rewritten) + "\n"
        patch_file = Path(tmp) / "p.diff"
        patch_file.write_text(patch_text)
        result = subprocess.run(
            ["patch", "-p0", "--batch", "-i", str(patch_file), str(src)],
            cwd=tmp,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            # try with fuzz
            result = subprocess.run(
                ["patch", "-p0", "--batch", "--fuzz=5", "-i", str(patch_file), str(src)],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                return None
        return src.read_text()


def split_patch_by_file(patch: str) -> dict[str, str]:
    """Split a unified diff into per-file pieces (key = new path)."""
    chunks = {}
    cur_lines = []
    cur_new = None
    for line in patch.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if cur_new and cur_lines:
                chunks[cur_new] = "".join(cur_lines)
            cur_lines = [line]
            cur_new = None
        elif line.startswith("--- "):
            cur_lines.append(line)
        elif line.startswith("+++ "):
            new = line.split(" ", 1)[1].strip()
            if new.startswith("b/"):
                new = new[2:]
            cur_new = new
            cur_lines.append(line)
        else:
            cur_lines.append(line)
    if cur_new and cur_lines:
        chunks[cur_new] = "".join(cur_lines)
    return chunks


def classify_symbol_usage(file_text: str, symbol: str) -> dict:
    """Determine how `symbol` is referenced in the test file."""
    lines = file_text.splitlines()
    info = {
        "imported_directly": False,
        "imported_as": False,
        "attr_access_via_module": [],   # list of "module" names where module.symbol appears
        "string_literal_only": False,
        "bare_calls": 0,                # symbol followed by `(`
        "import_star_modules": [],      # `from X import *` modules in this file
        "import_lines": [],
        "context_examples": [],
    }
    sym_re = re.compile(rf"\b{re.escape(symbol)}\b")
    bare_call_re = re.compile(rf"\b{re.escape(symbol)}\s*\(")
    attr_call_re = re.compile(rf"\b([A-Za-z_][A-Za-z_0-9.]*)\.{re.escape(symbol)}\b")

    string_only_count = 0
    total_count = 0
    for i, line in enumerate(lines):
        if not sym_re.search(line):
            continue
        total_count += 1

        # Check imports
        if re.match(rf"\s*from\s+[^\s]+\s+import\s+(?:[^,()]+,\s*)*{re.escape(symbol)}\b(?:\s*,\s*[^,()]+)*\s*$", line):
            info["imported_directly"] = True
            info["import_lines"].append(line.strip())
        elif re.search(rf"\bimport\s+(?:[^,()]+,\s*)*{re.escape(symbol)}\s+as\s+", line):
            info["imported_as"] = True
            info["import_lines"].append(line.strip())
        elif re.match(rf"\s*from\s+[^\s]+\s+import\s+\(", line):
            # Multi-line parenthesised import — check next several lines
            joined = line
            for k in range(1, 30):
                if i + k >= len(lines):
                    break
                joined += " " + lines[i + k]
                if ")" in lines[i + k]:
                    break
            if re.search(rf"\b{re.escape(symbol)}\b", joined):
                info["imported_directly"] = True
                info["import_lines"].append(joined.strip()[:200])

        # Attribute access via a module
        for m in attr_call_re.finditer(line):
            info["attr_access_via_module"].append(m.group(1))

        # Bare calls
        if bare_call_re.search(line):
            info["bare_calls"] += 1

        # String literal? naive: is the match between quotes?
        if re.search(rf"['\"][^'\"]*\b{re.escape(symbol)}\b[^'\"]*['\"]", line):
            string_only_count += 1

        if len(info["context_examples"]) < 3:
            info["context_examples"].append(f"L{i+1}: {line.strip()[:160]}")

    # Capture import-star modules (could re-export)
    for line in lines:
        m = re.match(r"\s*from\s+([^\s]+)\s+import\s+\*", line)
        if m:
            info["import_star_modules"].append(m.group(1))

    info["string_literal_only"] = (string_only_count == total_count and total_count > 0)

    return info


def verdict_from_usage(info: dict) -> str:
    if info["imported_directly"] or info["imported_as"]:
        return "STRICT (direct import)"
    if info["attr_access_via_module"]:
        return "STRICT (module attribute access)"
    if info["bare_calls"] > 0 and not info["string_literal_only"]:
        # Bare call without import — could be from `import *` re-export
        if info["import_star_modules"]:
            return "POSSIBLY-FLEXIBLE (bare call but file has `import *`)"
        return "STRICT (bare call without import — likely missing context)"
    if info["string_literal_only"]:
        return "FLEXIBLE (string literal only — symbol is a key, not an identifier)"
    return "AMBIGUOUS"


# ---- Main ----

def main():
    print(f"Verifying {len(suspects)} leakage suspects against actual test files\n")

    final_verdicts = []
    for r in suspects:
        iid = r["instance_id"]
        inst = by_id[iid]
        leaked = sorted(set(r["test_references_new_top_symbols"]))
        print("=" * 100)
        print(f"INSTANCE: {iid}")
        print(f"REPO: {inst['repo']}  base_commit: {inst['base_commit']}")
        print(f"LEAKED SYMBOLS: {leaked}")

        per_file_patches = split_patch_by_file(inst["test_patch"])
        # Pick test files that contain references to any leaked symbol in their added lines
        relevant_files = []
        for path, chunk in per_file_patches.items():
            added = "\n".join(l[1:] for l in chunk.splitlines() if l.startswith("+") and not l.startswith("+++"))
            if any(re.search(rf"\b{re.escape(s)}\b", added) for s in leaked):
                relevant_files.append(path)

        print(f"Relevant test files: {relevant_files}")

        instance_verdicts = []
        for path in relevant_files:
            print(f"\n  --- {path} ---")
            original = fetch_file_at_commit(inst["repo"], inst["base_commit"], path)
            if original is None:
                # File didn't exist before — created by test_patch entirely
                print(f"  (file did not exist at base_commit — created by test_patch)")
                # Build content from test_patch added lines (rough)
                added = "\n".join(l[1:] for l in per_file_patches[path].splitlines() if l.startswith("+") and not l.startswith("+++"))
                file_text = added
            else:
                patched = apply_patch_to_text(original, per_file_patches[path])
                if patched is None:
                    print(f"  (could not apply test_patch — falling back to original + added lines)")
                    added = "\n".join(l[1:] for l in per_file_patches[path].splitlines() if l.startswith("+") and not l.startswith("+++"))
                    file_text = original + "\n" + added
                else:
                    file_text = patched

            for sym in leaked:
                if not re.search(rf"\b{re.escape(sym)}\b", file_text):
                    continue
                info = classify_symbol_usage(file_text, sym)
                v = verdict_from_usage(info)
                print(f"     [{sym}]  {v}")
                if info["import_lines"]:
                    print(f"        imports: {info['import_lines'][:2]}")
                if info["attr_access_via_module"]:
                    mods = sorted(set(info["attr_access_via_module"]))
                    print(f"        attribute access on: {mods}")
                if info["context_examples"]:
                    print(f"        first usage: {info['context_examples'][0]}")
                instance_verdicts.append((sym, v))

        # Per-instance overall verdict: if any symbol is STRICT, instance is STRICT
        if any("STRICT" in v for _, v in instance_verdicts):
            overall = "STRICT — renamed implementation would fail"
        elif all("FLEXIBLE" in v for _, v in instance_verdicts):
            overall = "FLEXIBLE — naming doesn't matter"
        else:
            overall = "MIXED / AMBIGUOUS"
        print(f"\n  >>> OVERALL: {overall}")
        final_verdicts.append((iid, overall, instance_verdicts))

    print("\n" + "=" * 100)
    print("SUMMARY")
    print("=" * 100)
    for iid, overall, _ in final_verdicts:
        print(f"  {iid:45s}  {overall}")

    out = {
        "verdicts": [
            {"instance_id": iid, "overall": overall, "symbols": [{"sym": s, "verdict": v} for s, v in syms]}
            for iid, overall, syms in final_verdicts
        ]
    }
    with open("/home/davidet/SWE-bench/notes/feature_analysis/verification.json", "w") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()
