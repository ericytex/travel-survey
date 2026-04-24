
import pandas as pd
from pathlib import Path

dict_file = Path("IMMRSEUG/New_Version/TravelSurveyImmrse_DataDictionary_2023-06-22.csv")
df = pd.read_csv(dict_file, low_memory=False, encoding='latin-1')

# Find the row
name_col = next((c for c in df.columns if 'variable' in c.lower() or 'field name' in c.lower()), None)
row = df[df[name_col].astype(str).str.strip() == 'intid']

if not row.empty:
    print("Found intid row")
    choice_col = next((c for c in df.columns if 'choices' in c.lower() or 'calculations' in c.lower()), None)
    choices = row.iloc[0][choice_col]
    print(f"Choices: {choices}")
    
    parts = str(choices).split('|')
    print(f"Number of parts: {len(parts)}")
    for i, part in enumerate(parts):
        print(f"Part {i}: '{part}'")
else:
    print("intid row not found!")
