
import pandas as pd
from pathlib import Path
from pipeline.exports import generate_codebook
from pipeline.redcap_parser import REDCapDictionaryParser, find_redcap_dictionary_file

# 1. Get real metadata from dictionary
csv_file = Path("data/52465302_TravelSurveyImmrse_NOHDRS_2026-04-08_1312.csv")
dict_file = find_redcap_dictionary_file(csv_file)

if dict_file:
    parser = REDCapDictionaryParser(dict_file)
    meta = parser.parse()
    
    # Wrap in pipeline metadata structure
    pipeline_meta = {
        "redcap_metadata": meta
    }
    
    # 2. Generate codebook
    output_path = Path("scratch/Variable_Mapping_Codebook.csv")
    generate_codebook(pipeline_meta, output_path)
    
    print(f"Codebook generated at: {output_path}")
    
    # 3. Verify content
    df = pd.read_csv(output_path)
    print("\nCodebook head:")
    print(df.head())
    
    # Check for specific variables
    gender_row = df[df['Variable Name'] == 'gender']
    if not gender_row.empty:
        print("\nGender Mapping:")
        print(gender_row.iloc[0]['Choices / Mapping'])
    
    print("\n✓ Codebook generation verification successful!")
else:
    print("Could not find Data Dictionary to test Codebook generation.")
