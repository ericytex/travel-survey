
import requests
import json

BASE_URL = "http://localhost:5000/api"

try:
    # Check Stage 2 data
    resp2 = requests.get(f"{BASE_URL}/stage/2/output")
    data2 = resp2.json()
    print(f"Stage 2 'intid' sample:")
    for r in data2['data'][:5]:
        print(f"  {r.get('intid')}")

    # Check Stage 3 data
    resp3 = requests.get(f"{BASE_URL}/stage/3/output")
    data3 = resp3.json()
    print(f"\nStage 3 'intid' sample:")
    for r in data3['data'][:5]:
        print(f"  {r.get('intid')}")

except Exception as e:
    print(f"Error: {e}")
