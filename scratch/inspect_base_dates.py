
import pyreadstat
from pathlib import Path
from pipeline.config import Config

uploads_dir = Path(Config.IMMRSEUG_UPLOADS_DIR)
candidates = list(uploads_dir.glob("IMMRSE_TravelSurvey_*.dta"))
if candidates:
    base_path = sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]
    print(f"Checking base file: {base_path}")
    df, meta = pyreadstat.read_dta(str(base_path))
    
    print("\nColumns with potentially numeric dates:")
    for col in df.columns:
        if 'date' in col.lower() or 'time' in col.lower():
            print(f"  {col}: dtype={df[col].dtype}, sample={df[col].iloc[0]}, format={meta.original_variable_types.get(col)}")
            if meta.variable_value_labels.get(col):
                print(f"    Has value labels")
else:
    print("No base uploads file found.")
