
from pathlib import Path
from pipeline.redcap_parser import REDCapDictionaryParser, find_redcap_dictionary_file
import json

csv_file = Path("data/52465302_TravelSurveyImmrse_NOHDRS_2026-04-08_1312.csv")
dict_file = find_redcap_dictionary_file(csv_file)
print(f"Using dictionary: {dict_file}")

if dict_file:
    parser = REDCapDictionaryParser(dict_file)
    meta = parser.parse()
    
    val_labels = meta.get('value_labels', {})
    print(f"Total variables with value labels: {len(val_labels)}")
    
    if 'intid' in val_labels:
        print("\nintid mapping found:")
        print(json.dumps(val_labels['intid'], indent=2))
    else:
        print("\nintid mapping NOT FOUND in value_labels!")
        
    # Check for occupation
    if 'occupation' in val_labels:
        print("\noccupation mapping found:")
        print(json.dumps(val_labels['occupation'], indent=2))
else:
    print("No dictionary file found!")
