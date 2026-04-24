
import requests
import json

BASE_URL = "http://localhost:5000/api"

try:
    # Search for 2026 in Stage 1
    resp = requests.get(f"{BASE_URL}/stage/1/output?search=2026")
    data = resp.json()
    print(f"Stage 1 search for '2026': found {data['total_rows']} rows")
    if data['data']:
        print("Sample 2026 records in Stage 1:")
        for r in data['data'][:5]:
            print(f"  {r.get('record_id')}: interviewtime={r.get('interviewtime')}, starttime={r.get('starttime')}")
    else:
        # Check first 5 rows of Stage 1 to see what's there
        resp2 = requests.get(f"{BASE_URL}/stage/1/output?per_page=5")
        data2 = resp2.json()
        print("\nStage 1 top 5 records:")
        for r in data2['data']:
            print(f"  {r.get('record_id')}: interviewtime={r.get('interviewtime')}, starttime={r.get('starttime')}")

except Exception as e:
    print(f"Error: {e}")
