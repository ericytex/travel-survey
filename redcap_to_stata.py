#!/usr/bin/env python3
"""
Transform REDCap ODM XML export to Stata .dta format

This script:
1. Parses REDCap XML (ODM format)
2. Extracts metadata (field definitions, types, labels, value labels)
3. Extracts data values
4. Handles checkbox fields, dates, and categorical variables
5. Exports to Stata format with proper labels
"""

import xml.etree.ElementTree as ET
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime
import re
from collections import defaultdict

# Namespace handling for XML
NS = {
    'odm': 'http://www.cdisc.org/ns/odm/v1.3',
    'redcap': 'https://projectredcap.org'
}

def parse_redcap_xml(xml_file):
    """Parse REDCap XML and extract metadata and data"""
    print(f"Parsing XML file: {xml_file}")
    tree = ET.parse(xml_file)
    root = tree.getroot()
    
    # Extract metadata
    metadata = extract_metadata(root)
    
    # Extract data
    data = extract_data(root, metadata)
    
    return metadata, data

def extract_metadata(root):
    """Extract field metadata from XML"""
    metadata = {
        'fields': {},
        'value_labels': {},
        'field_labels': {}
    }
    
    # Find MetaDataVersion - it can be under Study or directly under root
    md_version = root.find('.//odm:MetaDataVersion', NS)
    if md_version is None:
        raise ValueError("No MetaDataVersion found in XML")
    
    # Extract ItemDef elements (field definitions)
    for item_def in md_version.findall('.//odm:ItemDef', NS):
        oid = item_def.get('OID')
        # Handle namespace for redcap:Variable attribute
        var_name = None
        for key, value in item_def.attrib.items():
            if key.endswith('}Variable') or key == 'Variable':
                var_name = value
                break
        
        # Also try direct attribute access with namespace
        if not var_name:
            try:
                var_name = item_def.get(f'{{{NS["redcap"]}}}Variable')
            except:
                pass
        
        field_type = item_def.get(f'{{{NS["redcap"]}}}FieldType', '')
        if not field_type:
            # Try without namespace
            for key, value in item_def.attrib.items():
                if 'FieldType' in key:
                    field_type = value
                    break
        
        data_type = item_def.get('DataType', '')
        
        if not var_name:
            continue
        
        # Get field label
        question = item_def.find('.//odm:Question/odm:TranslatedText', NS)
        if question is None:
            # Try alternative path
            question = item_def.find('.//odm:TranslatedText', NS)
        field_label = question.text if question is not None and question.text else var_name
        
        metadata['fields'][oid] = {
            'variable': var_name,
            'field_type': field_type,
            'data_type': data_type,
            'oid': oid
        }
        metadata['field_labels'][var_name] = field_label
        
        # Extract value labels from CodeList
        code_list_ref = item_def.find('.//odm:CodeListRef', NS)
        if code_list_ref is not None:
            code_list_oid = code_list_ref.get('CodeListOID')
            value_labels = extract_value_labels(md_version, code_list_oid)
            if value_labels:
                metadata['value_labels'][var_name] = value_labels
    
    # Also check for checkbox fields that share the same variable name
    # REDCap checkboxes are stored as field___1, field___2, etc.
    checkbox_groups = defaultdict(list)
    for oid, field_info in metadata['fields'].items():
        var_name = field_info['variable']
        if field_info['field_type'] == 'checkbox':
            # Extract base name and option number
            match = re.match(r'(.+?)___(\d+)$', oid)
            if match:
                base_name = match.group(1)
                option_num = match.group(2)
                checkbox_groups[var_name].append((oid, option_num))
    
    metadata['checkbox_groups'] = dict(checkbox_groups)
    
    return metadata

def extract_value_labels(md_version, code_list_oid):
    """Extract value labels from CodeList"""
    if not code_list_oid:
        return None
    
    code_list = md_version.find(f'.//odm:CodeList[@OID="{code_list_oid}"]', NS)
    if code_list is None:
        return None
    
    value_labels = {}
    for code_item in code_list.findall('.//odm:CodeListItem', NS):
        coded_value = code_item.get('CodedValue')
        decode = code_item.find('.//odm:Decode/odm:TranslatedText', NS)
        if decode is not None and coded_value:
            value_labels[coded_value] = decode.text
    
    return value_labels if value_labels else None

def extract_data(root, metadata):
    """Extract data values from ClinicalData section or directly from root"""
    # Try to find ClinicalData first
    clinical_data = root.find('.//odm:ClinicalData', NS)
    
    # If no ClinicalData, look for SubjectData directly under root
    if clinical_data is None:
        # REDCap sometimes puts SubjectData directly under ODM root
        subject_data_elements = root.findall('.//odm:SubjectData', NS)
    else:
        subject_data_elements = clinical_data.findall('.//odm:SubjectData', NS)
    
    if not subject_data_elements:
        raise ValueError("No SubjectData found in XML")
    
    records = []
    field_map = {info['oid']: info['variable'] for info in metadata['fields'].values()}
    
    # Process each subject/record
    for subject_data in subject_data_elements:
        record = {}
        
        # Get record ID
        record_id_field = subject_data.get(f'{{{NS["redcap"]}}}RecordIdField', 'record_id')
        
        # Process all ItemData elements (they can be nested in FormData/ItemGroupData)
        for item_data in subject_data.findall('.//odm:ItemData', NS):
            oid = item_data.get('ItemOID')
            value = item_data.get('Value', '')
            
            if oid in field_map:
                var_name = field_map[oid]
                # Handle empty values
                if value == '' or value is None:
                    record[var_name] = np.nan
                else:
                    record[var_name] = value
        
        if record:
            records.append(record)
    
    # Convert to DataFrame
    if not records:
        raise ValueError("No data records found")
    
    df = pd.DataFrame(records)
    
    return df

def transform_data(df, metadata):
    """Apply transformations to data"""
    print("Applying data transformations...")
    
    # Handle checkbox fields - combine into single variables
    for var_name, checkbox_list in metadata['checkbox_groups'].items():
        if not checkbox_list:
            continue
        
        # Create a combined variable for checkboxes
        # Check if any checkbox option is selected (value = 1)
        checkbox_cols = [f"{var_name}___{num}" for _, num in checkbox_list]
        existing_cols = [col for col in checkbox_cols if col in df.columns]
        
        if existing_cols:
            # Create combined variable (comma-separated list of selected options)
            def combine_checkboxes(row):
                selected = []
                for col in existing_cols:
                    if col in row and pd.notna(row[col]) and str(row[col]) == '1':
                        # Extract option number
                        match = re.search(r'___(\d+)$', col)
                        if match:
                            selected.append(match.group(1))
                return ','.join(selected) if selected else ''
            
            # Keep individual checkbox columns but also create combined variable
            # For Stata, we'll keep both formats
            pass  # We'll keep individual columns for now
    
    # Convert data types
    for oid, field_info in metadata['fields'].items():
        var_name = field_info['variable']
        if var_name not in df.columns:
            continue
        
        field_type = field_info['field_type']
        data_type = field_info['data_type']
        
        # Convert numeric fields
        if field_type in ['text', 'calc'] and data_type == 'integer':
            df[var_name] = pd.to_numeric(df[var_name], errors='coerce')
        elif data_type == 'integer':
            df[var_name] = pd.to_numeric(df[var_name], errors='coerce')
        elif data_type == 'float':
            df[var_name] = pd.to_numeric(df[var_name], errors='coerce')
        
        # Convert boolean/checkbox fields
        if field_type == 'checkbox' or data_type == 'boolean':
            df[var_name] = pd.to_numeric(df[var_name], errors='coerce').astype('Int64')
        
        # Convert dates
        if field_type == 'text' and 'date' in str(field_info.get('text_validation', '')).lower():
            df[var_name] = pd.to_datetime(df[var_name], errors='coerce', format='%Y-%m-%d')
    
    return df

def export_to_stata(df, metadata, output_file):
    """Export DataFrame to Stata format with labels"""
    print(f"Exporting to Stata format: {output_file}")
    
    # Prepare variable labels
    variable_labels = {}
    for var_name in df.columns:
        if var_name in metadata['field_labels']:
            label = metadata['field_labels'][var_name]
            # Truncate to 80 characters (Stata limit)
            variable_labels[var_name] = label[:80]
    
    # Prepare value labels
    value_label_dict = {}
    for var_name in df.columns:
        if var_name in metadata['value_labels']:
            value_labels = metadata['value_labels'][var_name]
            # Create value label name (Stata format)
            label_name = f"lbl_{var_name}"[:32]  # Stata limit is 32 chars
            value_label_dict[var_name] = (label_name, value_labels)
    
    # Export to Stata
    # Note: pandas to_stata has limitations with value labels
    # We'll export basic version first, then can enhance with pyreadstat if available
    try:
        # Try using pyreadstat for better label support
        import pyreadstat
        print("Using pyreadstat for enhanced label support...")
        
        # Prepare value labels in pyreadstat format
        # variable_value_labels maps variable names directly to value label dicts
        # Format: {var_name: {numeric_value: label, ...}}
        # Value labels must have numeric keys
        formatted_value_labels = {}
        for var_name, (label_name, labels) in value_label_dict.items():
            # Convert string keys to numeric if possible
            numeric_labels = {}
            for key, label in labels.items():
                try:
                    # Try to convert to int first, then float
                    num_key = int(key)
                except (ValueError, TypeError):
                    try:
                        num_key = float(key)
                    except (ValueError, TypeError):
                        # Skip non-numeric keys
                        continue
                numeric_labels[num_key] = label
            if numeric_labels:
                formatted_value_labels[var_name] = numeric_labels
        
        # pyreadstat API: column_labels for variable labels, variable_value_labels for value labels
        pyreadstat.write_dta(
            df,
            str(output_file),
            column_labels=variable_labels,
            variable_value_labels=formatted_value_labels if formatted_value_labels else None
        )
        print("Successfully exported with pyreadstat!")
        
    except ImportError:
        print("pyreadstat not available, using pandas (limited label support)...")
        # Fallback to pandas
        df.to_stata(output_file, write_index=False, version=118)
        print("Exported with pandas. Note: Value labels not included.")
        print("To get value labels, install pyreadstat: pip install pyreadstat")
    except Exception as e:
        print(f"Error with pyreadstat: {e}")
        print("Falling back to pandas...")
        # Fallback to pandas
        df.to_stata(output_file, write_index=False, version=118)
        print("Exported with pandas. Note: Value labels not included.")

def main():
    """Main function"""
    # File paths
    xml_file = Path(__file__).parent / "2TravelSurveyImmrse_2026-01-08_1116.REDCap.xml"
    output_file = Path(__file__).parent / "TravelSurveyImmrse.dta"
    
    if not xml_file.exists():
        print(f"Error: XML file not found: {xml_file}")
        return
    
    try:
        # Parse XML
        metadata, df = parse_redcap_xml(xml_file)
        print(f"Found {len(df)} records and {len(df.columns)} variables")
        
        # Transform data
        df = transform_data(df, metadata)
        
        # Export to Stata
        export_to_stata(df, metadata, output_file)
        
        print(f"\nSuccess! Output saved to: {output_file}")
        print(f"Records: {len(df)}")
        print(f"Variables: {len(df.columns)}")
        
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()

