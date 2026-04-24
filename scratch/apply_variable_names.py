import pandas as pd
import re
from pathlib import Path
import logging

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s: %(message)s')
logger = logging.getLogger(__name__)

def parse_do_file(do_file_path):
    """Parse STATA .do file to get variable names in order."""
    variable_names = []
    
    logger.info(f"Parsing .do file: {do_file_path}")
    
    # Try Latin-1 as Stata files often use it
    with open(do_file_path, 'r', encoding='latin-1') as f:
        content = f.read()
        
    # Parse variable names from import delimited statement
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
    
    return variable_names

def apply_variable_names(csv_path, do_path, output_path):
    """Replace CSV headers with short variable names from .do file."""
    # Parse DO file for variable names
    variable_names = parse_do_file(do_path)
    
    if not variable_names:
        logger.error("Could not find variable list in .do file.")
        return
    
    # Load CSV
    logger.info(f"Loading CSV: {csv_path}")
    # We skip the first row (the existing descriptive labels) and use our variable names as headers
    # Or we can just load it normally and then replace columns
    df = pd.read_csv(csv_path, low_memory=False)
    
    csv_cols = list(df.columns)
    logger.info(f"CSV has {len(csv_cols)} columns.")
    
    if len(csv_cols) != len(variable_names):
        logger.warning(f"Column count mismatch: CSV has {len(csv_cols)}, DO file has {len(variable_names)}")
        # We'll use the smaller count
        num_cols = min(len(csv_cols), len(variable_names))
        df = df.iloc[:, :num_cols]
        variable_names = variable_names[:num_cols]
        logger.info(f"Adjusted to {num_cols} columns.")
        
    # Assign new headers
    df.columns = variable_names
    
    # Save to output
    logger.info(f"Saving CSV with variable names to: {output_path}")
    df.to_csv(output_path, index=False)
    logger.info("Done!")

if __name__ == "__main__":
    PROJECT_ROOT = Path("/Users/ericwatyekele/IMMRSE U/TRAVEL-SURVEY")
    CSV_FILE = PROJECT_ROOT / "TravelSurveyImmrse_DATA_LABELS_2026-04-22_1541.csv"
    DO_FILE = PROJECT_ROOT / "data/0b04ee50_TravelSurveyImmrse_STATA_2026-04-08_1312.do"
    OUTPUT_FILE = PROJECT_ROOT / "TravelSurveyImmrse_WITH_VARIABLE_NAMES.csv"
    
    apply_variable_names(CSV_FILE, DO_FILE, OUTPUT_FILE)
