
import json
from pathlib import Path

versions_path = Path("metadata/versions.json")
with open(versions_path, 'r') as f:
    versions = json.load(f)

for i in range(1, 6):
    v = versions[-i]
    print(f"Version {v['version_id']} ({v['timestamp']}):")
    for s_id, s_info in v["stages"].items():
        print(f"  Stage {s_id}: {s_info.get('status')}, rows={s_info.get('output_info', {}).get('rows_after')}")
