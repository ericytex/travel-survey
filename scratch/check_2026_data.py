
import requests
import json

BASE_URL = "http://localhost:5000/api"

try:
    # Search for 2026 in Stage 2
    resp = requests.get(f"{BASE_URL}/stage/2/output?search=2026")
    data = resp.json()
    print(f"Stage 2 search for '2026': found {data['total_rows']} rows")
    if data['data']:
        print("Sample 2026 records:")
        for r in data['data'][:5]:
            print(f"  {r.get('record_id')}: starttime={r.get('starttime')}, date={r.get('date')}, barcode={r.get('barcode')}")

    # Search for 2026 in Stage 3
    resp3 = requests.get(f"{BASE_URL}/stage/3/output?search=2026")
    data3 = resp3.json()
    print(f"\nStage 3 search for '2026': found {data3['total_rows']} rows")
    if data3['data']:
        print("Sample 2026 records:")
        for r in data3['data'][:5]:
            print(f"  {r.get('record_id')}: starttime={r.get('starttime')}, date={r.get('date')}, barcode={r.get('barcode')}")

except Exception as e:
    print(f"Error: {e}")
