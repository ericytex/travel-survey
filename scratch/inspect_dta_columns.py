import pandas as pd
import sys
import os

# Find a .dta file to inspect
dta_files = [f for f in os.listdir('.') if f.endswith('.dta')]
if not dta_files:
    print("No .dta files found in current directory.")
    sys.exit(1)

target_file = dta_files[0]
print(f"Inspecting file: {target_file}")

try:
    # Read without converting dates to see raw values
    df, meta = pd.read_stata(target_file, iterator=True)
    df = next(df)
    
    col = 'dateofnight1st1'
    if col in df.columns:
        print(f"\nColumn: {col}")
        print(f"Dtype: {df[col].dtype}")
        print(f"Sample values (first 5):\n{df[col].head()}")
        
        # Check metadata if available
        # pandas.read_stata doesn't easily give format strings in the same call as data
        # unless using pyreadstat or specialized readers
    else:
        print(f"\nColumn '{col}' not found.")
        print("Available columns:", df.columns.tolist()[:10], "...")

    # Also check 'starttime'
    if 'starttime' in df.columns:
        print(f"\nColumn: starttime")
        print(f"Dtype: {df['starttime'].dtype}")
        print(f"Sample values (first 5):\n{df['starttime'].head()}")

except Exception as e:
    print(f"Error: {e}")
