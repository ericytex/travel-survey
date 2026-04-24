
import json
from pathlib import Path

state_file = Path("state/pipeline_state.json")
if state_file.exists():
    with open(state_file, 'r') as f:
        state = json.load(f)
    
    metadata = state.get('metadata', {})
    redcap_meta = metadata.get('redcap_metadata', {})
    value_labels = redcap_meta.get('value_labels', {})
    
    print("Value Labels Keys:", list(value_labels.keys()))
    
    if 'intid' in value_labels:
        print("\nintid mapping:")
        print(json.dumps(value_labels['intid'], indent=2))
    
    # Check for any other column that might have 'Test' as a label
    for col, mapping in value_labels.items():
        for code, label in mapping.items():
            if 'Test' in str(label):
                print(f"\nFound 'Test' in column '{col}', code '{code}': {label}")
else:
    print("State file not found at state/pipeline_state.json")
