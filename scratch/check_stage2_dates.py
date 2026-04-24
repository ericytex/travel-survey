
import requests
import json

BASE_URL = "http://localhost:5000/api"

try:
    # Check Stage 2 data
    resp2 = requests.get(f"{BASE_URL}/stage/2/output?per_page=10")
    data2 = resp2.json()
    print("Stage 2 sample 'starttime':")
    for r in data2['data']:
        print(f"  {r.get('record_id')}: {r.get('starttime')}")

except Exception as e:
    print(f"Error: {e}")
