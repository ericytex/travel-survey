
import pandas as pd
import numpy as np
from pipeline.stages import Stage2_Cleaning

# 1. Test Data Setup
df = pd.DataFrame({
    'record_id': [1, 2, 3],
    'starttime': ["2024-01-19 10:00:00", "2024-01-20 11:00:00", "2024-01-21 12:00:00"],
    'dateofnight1st1': [23376, 23385, 23400],  # All integers (Stata dates)
    'dateofnightlast1': ["2024-01-10", "2024-01-20", ""], # Strings
})

# Mock metadata
metadata = {
    'redcap_metadata': {
        'date_formats': {
            'dateofnight1st1': {'type': 'date', 'format': 'YMD'},
            'dateofnightlast1': {'type': 'date', 'format': 'YMD'}
        }
    }
}

print("Original Dataframe:")
print(df)
print(df.dtypes)

# 2. Run _process_dates
stage = Stage2_Cleaning("test", {})
info = stage._process_dates(df, metadata)

print("\nProcessed Dataframe:")
print(df)
print(df.dtypes)
print("\nProcess Info:", info)

# 3. Verification
assert pd.api.types.is_datetime64_any_dtype(df['starttime'])
assert pd.api.types.is_datetime64_any_dtype(df['dateofnight1st1'])
assert pd.api.types.is_datetime64_any_dtype(df['dateofnightlast1'])

# Check specific value conversion
# 23385 Stata days should be 2024-01-19
stata_date = pd.Timestamp("1960-01-01") + pd.Timedelta(days=23385)
print(f"df.loc[1, 'dateofnight1st1']: {df.loc[1, 'dateofnight1st1']} ({type(df.loc[1, 'dateofnight1st1'])})")
print(f"stata_date: {stata_date} ({type(stata_date)})")
assert df.loc[1, 'dateofnight1st1'] == stata_date
print("\n✓ Verification successful!")
