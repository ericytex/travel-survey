
import pandas as pd
from pathlib import Path
from pipeline.redcap_parser import load_redcap_nohdrs_csv
import pyreadstat

csv_file = Path("data/383b691a_TravelSurveyImmrse_DATA_NOHDRS_2026-04-08_1312.csv")
do_file = Path("data/52465302_TravelSurveyImmrse_STATA_2026-04-08_1312.do")

print(f"Loading {csv_file} with {do_file}...")
df, metadata = load_redcap_nohdrs_csv(csv_file, do_file)

print("\nColumn types in Stage 1 dataframe:")
cols_to_check = ["starttime", "dateofnight1st1", "dateofnightlast1"]
for col in cols_to_check:
    if col in df.columns:
        print(f"{col}: {df[col].dtype}")
        print(f"First 5 values:\n{df[col].head()}")
    else:
        print(f"{col} not found in columns")

# Simulate saving Stage 1 output
output_file = "scratch/stage1_test_output.dta"
print(f"\nWriting to {output_file}...")
pyreadstat.write_dta(df, output_file)

# Read it back
print("\nReading back from .dta...")
df_back, meta_back = pyreadstat.read_dta(output_file)
for col in cols_to_check:
    if col in df_back.columns:
        print(f"{col}: {df_back[col].dtype}")
        print(f"First 5 values:\n{df_back[col].head()}")
