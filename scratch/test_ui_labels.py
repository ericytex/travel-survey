
import pandas as pd
import json
from pipeline.pipeline import Pipeline
# from pipeline.web_ui import app

# 1. Setup a dummy pipeline with metadata
pipeline = Pipeline()
pipeline.metadata = {
    "redcap_metadata": {
        "value_labels": {
            "gender": {1: "Male", 2: "Female"},
            "occupation": {1: "Farmer", 2: "Trader"}
        }
    }
}

# 2. Create a dummy dataframe
df = pd.DataFrame({
    "record_id": [1, 2],
    "gender": [1, 2],
    "occupation": [2, 1]
})

# 3. Test the logic from web_ui.py (locally first)
def test_label_mapping(df, value_labels):
    records = []
    for _, row in df.iterrows():
        record = {}
        for col in df.columns:
            value = row[col]
            display_value = value
            if col in value_labels and value is not None:
                mapping = value_labels[col]
                if value in mapping:
                    display_value = f"{mapping[value]} ({value})"
            record[col] = display_value
        records.append(record)
    return records

records = test_label_mapping(df, pipeline.metadata["redcap_metadata"]["value_labels"])
print("Enriched Records:")
print(json.dumps(records, indent=2))

# 4. Verify
assert records[0]["gender"] == "Male (1)"
assert records[1]["gender"] == "Female (2)"
assert records[0]["occupation"] == "Trader (2)"

print("\n✓ UI Label Mapping verification successful!")
