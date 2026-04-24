
import requests
import json

BASE_URL = "http://localhost:5000/api"

try:
    # 1. Get Stage 2 data to find some record_ids
    resp2 = requests.get(f"{BASE_URL}/stage/2/output?per_page=100")
    data2 = resp2.json()
    stage2_records = {r.get('record_id'): r for r in data2['data'] if r.get('record_id')}
    sample_ids = list(stage2_records.keys())[:5]
    print(f"Found sample record_ids in Stage 2: {sample_ids}")

    # 2. Get Stage 3 data and search for these record_ids
    resp3 = requests.get(f"{BASE_URL}/stage/3/output?per_page=1000") # Get more rows
    data3 = resp3.json()
    stage3_records = {r.get('record_id'): r for r in data3['data'] if r.get('record_id')}
    
    print("\nComparing records:")
    for rid in sample_ids:
        r2 = stage2_records.get(rid)
        r3 = stage3_records.get(rid)
        if r3:
            print(f"Record {rid}:")
            # Check a few categorical columns
            for col in ['intid', 'gender', 'occupation']:
                val2 = r2.get(col)
                val3 = r3.get(col)
                status = "MATCH" if val2 == val3 else "MISMATCH!"
                print(f"  {col}: S2={val2} | S3={val3} -> {status}")
        else:
            print(f"Record {rid}: NOT FOUND in Stage 3 output!")

except Exception as e:
    print(f"Error: {e}")
