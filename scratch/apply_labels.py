import pandas as pd
import re
from pathlib import Path
import logging

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

def parse_do_file(do_file_path):
    """Parse STATA .do file to get variable names and labels in order."""
    variable_names = []
    variable_labels = {}
    
    logger.info(f"Parsing .do file: {do_file_path}")
    
    # Try Latin-1 as Stata files often use it
    with open(do_file_path, 'r', encoding='latin-1') as f:
        content = f.read()
        
    # 1. Parse variable names from import delimited statement
    # This gives us the correct order of columns
    import_pattern = r'import\s+delimited\s+(.+?)\s+using'
    import_match = re.search(import_pattern, content, re.IGNORECASE | re.DOTALL)
    if import_match:
        vars_section = import_match.group(1).strip()
        vars_section = re.sub(r'\s+', ' ', vars_section)
        # Filter out keywords and handle comma-separated names
        potential_vars = [v.strip() for v in vars_section.split() if v.strip()]
        keywords = {'using', 'varnames', 'nonames', 'clear', 'version'}
        variable_names = [v for v in potential_vars if v.lower() not in keywords and not v.startswith(',')]
        logger.info(f"Found {len(variable_names)} variables in order.")
    
    # 2. Parse variable labels
    label_pattern = r'label\s+variable\s+(\w+)\s+"([^"]*)"'
    label_matches = re.finditer(label_pattern, content, re.IGNORECASE)
    for m in label_matches:
        var_name = m.group(1)
        label = m.group(2)
        variable_labels[var_name] = label
    
    logger.info(f"Found {len(variable_labels)} labels.")
    
    return variable_names, variable_labels

def label_csv_columns(csv_path, do_path, output_path):
    """Re-label CSV columns based on .do file dictionary."""
    # Parse DO file
    do_vars, do_labels = parse_do_file(do_path)
    
    if not do_vars:
        logger.error("Could not find variable list in .do file.")
        return
    
    # Load CSV
    logger.info(f"Loading CSV: {csv_path}")
    df = pd.read_csv(csv_path, low_memory=False)
    
    csv_cols = list(df.columns)
    logger.info(f"CSV has {len(csv_cols)} columns.")
    
    # Map columns to labels
    new_labels = []
    
    # We assume the CSV columns match the DO file variables in order
    num_to_map = min(len(csv_cols), len(do_vars))
    
    seen_labels = {}
    
    for i in range(num_to_map):
        var_name = do_vars[i]
        label = do_labels.get(var_name, var_name) # Fallback to var name if no label
        
        # Handle duplicates (like recordopdnum2/3 having same label)
        if label in seen_labels:
            seen_labels[label] += 1
            # Append variable name or suffix to keep unique
            # For trip related stuff, usually the label is enough if it has "tripX"
            # But for duplicates, we'll append the var name in brackets
            final_label = f"{label} [{var_name}]"
        else:
            seen_labels[label] = 1
            final_label = label
            
        new_labels.append(final_label)
    
    # If CSV has more columns than DO file, keep original names for extra ones
    if len(csv_cols) > len(do_vars):
        logger.warning(f"CSV has {len(csv_cols) - len(do_vars)} extra columns. Keeping original names.")
        new_labels.extend(csv_cols[len(do_vars):])
        
    # Assign new headers
    df.columns = new_labels
    
    # Save to output
    logger.info(f"Saving labeled CSV to: {output_path}")
    df.to_csv(output_path, index=False)
    logger.info("Done!")

if __name__ == "__main__":
    PROJECT_ROOT = Path("/Users/ericwatyekele/IMMRSE U/TRAVEL-SURVEY")
    CSV_FILE = PROJECT_ROOT / "TravelSurveyImmrse_DATA_LABELS_2026-04-22_1541.csv"
    DO_FILE = PROJECT_ROOT / "data/0b04ee50_TravelSurveyImmrse_STATA_2026-04-08_1312.do"
    OUTPUT_FILE = PROJECT_ROOT / "TravelSurveyImmrse_LABELED_CLEAN.csv"
    
    label_csv_columns(CSV_FILE, DO_FILE, OUTPUT_FILE)
