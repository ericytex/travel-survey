
import requests
import json
import pandas as pd

BASE_URL = "http://localhost:5000/api"

try:
    # 1. Get Stage 3 output
    resp = requests.get(f"{BASE_URL}/stage/3/output?per_page=100")
    data = resp.json()
    
    df = pd.DataFrame(data['data'])
    
    print("Stage 3 Data Sample (First 10 rows):")
    cols = [c for c in ['record_id', 'barcode', 'intid', 'gender', 'monthyear'] if c in df.columns]
    print(df[cols].head(10))
    
    print("\nColumn types in JSON response:")
    for col in cols:
        val = data['data'][0].get(col)
        print(f"  {col}: {type(val)} (Example: {val})")

except Exception as e:
    print(f"Error: {e}")
