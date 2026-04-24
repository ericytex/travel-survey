
import requests
import json
import pandas as pd
from pathlib import Path

# 1. Start the app if not already running (but we know it is)
# Assuming it's on localhost:5000
BASE_URL = "http://localhost:5000/api"

try:
    # 2. Check status to see if it's initialized
    resp = requests.get(f"{BASE_URL}/status")
    status = resp.json()
    print("Pipeline Status:", status.get('status'))
    
    # 3. If it's initialized, check Stage 2 output (where labels should be applied)
    # We'll try to find a stage that has data
    for s in range(1, 6):
        resp = requests.get(f"{BASE_URL}/stage/{s}/output")
        if resp.status_code == 200:
            data = resp.json()
            print(f"\nChecking Stage {s} data...")
            
            # Look for gender or occupation or intid
            target_cols = ['gender', 'occupation', 'intid', 'mrccode']
            found_data = False
            for record in data['data'][:10]:
                for col in target_cols:
                    if col in record:
                        print(f"  {col}: {record[col]} (Raw type: {type(record[col])})")
                        found_data = True
            
            if found_data:
                break
    else:
        print("\nNo stage output data available yet. Please run the pipeline.")

except Exception as e:
    print(f"Error: {e}")
