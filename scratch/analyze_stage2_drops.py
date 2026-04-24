
import json
from pathlib import Path

versions_path = Path("metadata/versions.json")
with open(versions_path, 'r') as f:
    versions = json.load(f)

latest = versions[-1]
stage2 = latest["stages"].get("2", {})
print(f"Stage 2 Results:")
print(f"  Rows Before: {stage2.get('output_info', {}).get('rows_before')}")
print(f"  Rows After: {stage2.get('output_info', {}).get('rows_after')}")
print(f"  Rows Removed: {stage2.get('output_info', {}).get('rows_removed')}")

print("\nDrops Details:")
for drop in stage2.get("output_info", {}).get("rows_dropped_details", []):
    print(f"  - {drop.get('reason')}: {drop.get('count')} rows")
    if drop.get("record_ids_preview"):
        print(f"    Preview: {drop.get('record_ids_preview')[:10]}")
