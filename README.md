# REDCap to Stata Conversion

This directory contains scripts to transform REDCap ODM XML exports into Stata (.dta) format.

## Files

- `2TravelSurveyImmrse_2026-01-08_1116.REDCap.xml` - REDCap export file (metadata + data)
- `redcap_to_stata.py` - Python script to convert XML to Stata format
- `requirements.txt` - Python package dependencies
- `TravelSurveyImmrse.dta` - Output Stata file (generated)

## Setup

1. Create a virtual environment (recommended):
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

2. Install dependencies:
```bash
pip install -r requirements.txt
```

## Usage

Run the conversion script:
```bash
python3 redcap_to_stata.py
```

The script will:
1. Parse the REDCap XML file
2. Extract field metadata (names, types, labels, value labels)
3. Extract data values
4. Apply transformations (data types, dates, etc.)
5. Export to Stata format with proper variable labels and value labels

Output will be saved as `TravelSurveyImmrse.dta` in the same directory.

## Transformation Steps

The script performs the following transformations:

1. **Metadata Extraction**: Parses field definitions, types, and labels from the XML
2. **Data Extraction**: Extracts all data values from the ClinicalData section
3. **Data Type Conversion**: 
   - Converts integer/float fields to numeric types
   - Converts checkbox/boolean fields to integers
   - Converts date fields to datetime format
4. **Value Labels**: Applies value labels for categorical variables (dropdowns, radio buttons)
5. **Variable Labels**: Adds descriptive labels for all variables
6. **Export**: Writes to Stata format with full label support

## Output

The generated Stata file includes:
- All variables from the REDCap project
- Variable labels (descriptions)
- Value labels (for categorical variables)
- Proper data types
- 443 records and 88 variables (for this dataset)

## Notes

- Checkbox fields are kept as individual variables (e.g., `malariameds___1`, `malariameds___2`)
- Date fields are converted to Stata date format
- Missing values are properly handled
- The script uses `pyreadstat` for enhanced label support (falls back to pandas if not available)

# travel-survey
