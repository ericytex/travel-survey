
import requests
import json

BASE_URL = "http://localhost:5000/api"

try:
    # We can't easily get metadata directly from the UI API if it doesn't expose it
    # But we can check the Codebook endpoint I added!
    resp = requests.get(f"{BASE_URL}/export/codebook")
    if resp.status_code == 200:
        # It's a CSV, let's look at it
        content = resp.text
        print("Codebook first 20 lines:")
        print("\n".join(content.split("\n")[:20]))
    else:
        print(f"Failed to get codebook: {resp.status_code} {resp.text}")

except Exception as e:
    print(f"Error: {e}")
