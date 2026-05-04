"""Cross-check leakage suspects against SWE-bench Verified."""
import json
from datasets import load_dataset

with open("/home/davidet/SWE-bench/notes/feature_analysis/results.json") as f:
    data = json.load(f)

verified = load_dataset("SWE-bench/SWE-bench_Verified", split="test")
verified_ids = {x["instance_id"] for x in verified}

print(f"SWE-bench Verified size: {len(verified_ids)}")
print()

print("Stage III leakage suspects vs Verified inclusion:")
print("=" * 80)
suspects = [r for r in data["rows"] if r["test_references_new_top_symbols"]]
in_verified = []
not_in_verified = []
for r in suspects:
    iid = r["instance_id"]
    if iid in verified_ids:
        in_verified.append(iid)
    else:
        not_in_verified.append(iid)

print(f"Suspects IN Verified: {len(in_verified)}")
for iid in in_verified:
    print(f"   {iid}")
print()
print(f"Suspects NOT in Verified: {len(not_in_verified)}")
for iid in not_in_verified:
    print(f"   {iid}")

# Also: how many of the 160 features are in Verified?
print()
print("=" * 80)
all_features = [r["instance_id"] for r in data["rows"]]
features_in_verified = [iid for iid in all_features if iid in verified_ids]
print(f"Total feature candidates: {len(all_features)}")
print(f"Feature candidates in Verified: {len(features_in_verified)} ({100*len(features_in_verified)/len(all_features):.1f}%)")
