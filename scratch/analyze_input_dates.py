
import pandas as pd
import numpy as np

# Load the data
csv_file = "data/729bce8a_TravelSurveyImmrse_DATA_NOHDRS_2026-04-08_1312.csv"
df = pd.read_csv(csv_file, header=None, low_memory=False)

# Column 2 is starttime
starttime = df[2].astype(str)

# Try parsing
parsed = pd.to_datetime(starttime, errors='coerce')
failed = starttime[parsed.isna()]

print(f"Total rows: {len(df)}")
print(f"Failed to parse: {len(failed)}")
print("\nSample failed values:")
for v in failed.head(10):
    print(f"  {v}")

# Check years
years = parsed.dropna().dt.year.value_counts()
print("\nYear distribution (successfully parsed):")
print(years)
