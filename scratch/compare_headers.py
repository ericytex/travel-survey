import pandas as pd
import re
from pathlib import Path

def parse_do_file(do_file_path):
    variable_names = []
    variable_labels = {}
    
    with open(do_file_path, 'r', encoding='latin-1') as f:
        content = f.read()
        
    # Parse variable names from import statement
    pattern = r'import\s+delimited\s+(.+?)\s+using'
    match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
    if match:
        vars_section = match.group(1).strip()
        vars_section = re.sub(r'\s+', ' ', vars_section)
        # Handle keywords and commas
        potential_vars = [v.strip() for v in vars_section.split() if v.strip()]
        keywords = {'using', 'varnames', 'nonames', 'clear', 'version'}
        variable_names = [v for v in potential_vars if v.lower() not in keywords and not v.startswith(',')]
        
    # Parse variable labels
    label_pattern = r'label\s+variable\s+(\w+)\s+"([^"]*)"'
    label_matches = re.finditer(label_pattern, content, re.IGNORECASE)
    for m in label_matches:
        var_name = m.group(1)
        label = m.group(2)
        variable_labels[var_name] = label
        
    return variable_names, variable_labels

csv_file = '/Users/ericwatyekele/IMMRSE U/TRAVEL-SURVEY/TravelSurveyImmrse_DATA_LABELS_2026-04-22_1541.csv'
do_file = '/Users/ericwatyekele/IMMRSE U/TRAVEL-SURVEY/data/0b04ee50_TravelSurveyImmrse_STATA_2026-04-08_1312.do'

df = pd.read_csv(csv_file, nrows=0)
csv_headers = list(df.columns)

do_vars, do_labels = parse_do_file(do_file)

print(f"CSV columns: {len(csv_headers)}")
print(f"DO variables: {len(do_vars)}")
print(f"DO labels: {len(do_labels)}")

# Compare order
print("\nComparing headers:")
for i in range(min(len(csv_headers), len(do_vars))):
    var_name = do_vars[i]
    label_in_do = do_labels.get(var_name, "NO LABEL")
    header_in_csv = csv_headers[i]
    if label_in_do != header_in_csv:
        print(f"Index {i}: Mismatch!")
        print(f"  Var: {var_name}")
        print(f"  DO Label:  '{label_in_do}'")
        print(f"  CSV Header: '{header_in_csv}'")
    else:
        # print(f"Index {i}: Match ({var_name})")
        pass

# Check for columns in CSV not in DO
if len(csv_headers) > len(do_vars):
    print(f"\nExtra columns in CSV (starting at {len(do_vars)}):")
    for i in range(len(do_vars), len(csv_headers)):
        print(f"  {i}: {csv_headers[i]}")
elif len(do_vars) > len(csv_headers):
    print(f"\nExtra variables in DO (starting at {len(csv_headers)}):")
    for i in range(len(csv_headers), len(do_vars)):
        print(f"  {i}: {do_vars[i]}")
