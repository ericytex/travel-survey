
from pathlib import Path
from pipeline.redcap_parser import REDCapDictionaryParser, find_redcap_dictionary_file

# 1. Find the dictionary
csv_file = Path("data/52465302_TravelSurveyImmrse_NOHDRS_2026-04-08_1312.csv")
dict_file = find_redcap_dictionary_file(csv_file)
print(f"Found dictionary: {dict_file}")

if dict_file:
    # 2. Parse it
    parser = REDCapDictionaryParser(dict_file)
    meta = parser.parse()
    
    print("\nMetadata keys:", meta.keys())
    print("\nVariable Labels (first 5):")
    for var in list(meta['variable_labels'].keys())[:5]:
        print(f"  {var}: {meta['variable_labels'][var]}")
        
    print("\nValue Labels (first 5):")
    for var in list(meta['value_labels'].keys())[:5]:
        print(f"  {var}: {meta['value_labels'][var]}")
        
    print("\nDate Formats (first 5):")
    for var in list(meta['date_formats'].keys())[:5]:
        print(f"  {var}: {meta['date_formats'][var]}")

    # Specific check for intid and mrccode which we saw in the head earlier
    if 'intid' in meta['value_labels']:
        print(f"\nintid labels: {meta['value_labels']['intid']}")
    if 'mrccode' in meta['value_labels']:
        print(f"mrccode labels: {meta['value_labels']['mrccode']}")
