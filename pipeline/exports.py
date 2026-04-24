
import pandas as pd
from pathlib import Path
from typing import Dict, Optional
import logging

logger = logging.getLogger(__name__)

def generate_codebook(metadata: Dict, output_path: Path) -> Path:
    """
    Generate a Codebook (Variable Mapping) from REDCap metadata.
    
    Args:
        metadata: Pipeline metadata dictionary
        output_path: Path to save the codebook (CSV or Excel)
    """
    redcap_meta = metadata.get("redcap_metadata", {})
    if not redcap_meta:
        raise ValueError("No REDCap metadata found in pipeline state")
    
    var_labels = redcap_meta.get("variable_labels", {})
    val_labels = redcap_meta.get("value_labels", {})
    field_types = redcap_meta.get("field_types", {})
    
    # Get all unique variables from both labels and types
    all_vars = sorted(list(set(var_labels.keys()) | set(field_types.keys()) | set(val_labels.keys())))
    
    rows = []
    for var in all_vars:
        label = var_labels.get(var, "")
        f_type = field_types.get(var, "")
        
        choices_list = []
        if var in val_labels:
            for code, lab in val_labels[var].items():
                choices_list.append(f"{code}: {lab}")
        
        choices_str = " | ".join(choices_list)
        
        rows.append({
            "Variable Name": var,
            "Field Label": label,
            "Field Type": f_type,
            "Choices / Mapping": choices_str
        })
    
    df_codebook = pd.DataFrame(rows)
    
    if output_path.suffix.lower() == '.xlsx':
        df_codebook.to_excel(output_path, index=False)
    else:
        df_codebook.to_csv(output_path, index=False)
    
    logger.info(f"Generated codebook with {len(df_codebook)} entries at {output_path}")
    return output_path
