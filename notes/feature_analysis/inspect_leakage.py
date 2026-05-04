"""
For each Stage III leakage suspect, check if the symbol name appears in the issue text.
This determines whether the LLM has a fair chance at picking the right name.
"""
import json
import re
from datasets import load_dataset

with open("/home/davidet/SWE-bench/notes/feature_analysis/results.json") as f:
    data = json.load(f)

d = load_dataset("SWE-bench/SWE-bench", split="test")
by_id = {x["instance_id"]: x for x in d}

print(f"Total feature candidates: {data['total_features']}")
print(f"Leakage suspects: {data['leakage_suspect_count']}\n")

suspects = [r for r in data["rows"] if r["test_references_new_top_symbols"]]

for r in suspects:
    inst = by_id[r["instance_id"]]
    problem = inst["problem_statement"]
    leaked = r["test_references_new_top_symbols"]
    title = problem.split("\n", 1)[0][:120]
    print("=" * 100)
    print(f"INSTANCE: {r['instance_id']}")
    print(f"TITLE: {title}")
    print(f"NEW SYMBOLS REFERENCED IN TEST: {leaked}")
    print()
    # Check if each leaked symbol appears in problem statement
    issue_text = problem
    print("Symbol presence in issue text:")
    for sym in set(leaked):
        cnt = len(re.findall(rf"\b{re.escape(sym)}\b", issue_text))
        marker = "✓" if cnt > 0 else "✗"
        print(f"  {marker}  {sym:35s}  appears {cnt}x in problem_statement")
    # Also check in title specifically
    print()
    print("Issue first 600 chars:")
    print("  " + issue_text[:600].replace("\n", "\n  "))
    print()
