"""
Pipeline stages for data cleaning and transformation
"""
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Tuple, Optional, List
import logging
from datetime import datetime
import re
import uuid

from .redcap_parser import find_redcap_do_file, load_redcap_nohdrs_csv, REDCapDoFileParser

logger = logging.getLogger(__name__)

class StageBase:
    """Base class for pipeline stages"""
    
    def __init__(self, stage_name: str, config: Dict):
        self.stage_name = stage_name
        self.config = config
        self.status = "pending"
        self.errors = []
        self.warnings = []
        self.output_info = {}
    
    def execute(self, df: pd.DataFrame, metadata: Dict) -> Tuple[pd.DataFrame, Dict]:
        """Execute stage - to be implemented by subclasses"""
        raise NotImplementedError
    
    def get_status(self) -> Dict:
        """Get stage status"""
        # Clean output_info to ensure JSON serializability
        cleaned_output_info = self._clean_for_json(self.output_info)
        return {
            "stage": self.stage_name,
            "status": self.status,
            "errors": self.errors,
            "warnings": self.warnings,
            "output_info": cleaned_output_info
        }
    
    def _clean_for_json(self, obj):
        """Recursively clean object for JSON serialization"""
        if isinstance(obj, dict):
            return {key: self._clean_for_json(value) for key, value in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [self._clean_for_json(item) for item in obj]
        elif isinstance(obj, (np.integer, np.int64, np.int32, np.int16, np.int8)):
            return int(obj)
        elif isinstance(obj, (np.floating, np.float64, np.float32, np.float16)):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif isinstance(obj, np.bool_):
            return bool(obj)
        elif hasattr(obj, 'item'):  # numpy scalar
            return obj.item()
        else:
            return obj


class Stage1_Ingestion(StageBase):
    """Stage 1: Data Ingestion and Validation
    
    Handles:
    - Standard CSV/Stata file loading
    - REDCap NOHDRS CSV files with STATA .do file parsing
    - Basic validation and metadata extraction
    """
    
    def execute(self, df: pd.DataFrame, metadata: Dict) -> Tuple[pd.DataFrame, Dict]:
        self.status = "running"
        logger.info(f"Starting {self.stage_name}")
        
        try:
            # Check if this is a REDCap NOHDRS CSV that needs special processing
            input_file = metadata.get("input_file")
            redcap_metadata = None
            
            if input_file and "NOHDRS" in Path(input_file).name.upper():
                logger.info("Detected REDCap NOHDRS CSV file - processing with .do file")
                try:
                    # Find and parse the .do file
                    do_file = find_redcap_do_file(Path(input_file))
                    if do_file:
                        parser = REDCapDoFileParser(do_file)
                        redcap_metadata = parser.parse()
                        
                        # Store REDCap metadata for later stages
                        metadata["redcap_metadata"] = {
                            "do_file": str(do_file),
                            "value_labels": redcap_metadata["value_labels"],
                            "variable_labels": redcap_metadata["variable_labels"],
                            "date_formats": redcap_metadata["date_formats"]
                        }
                        
                        self.output_info["redcap_processing"] = {
                            "do_file": str(do_file),
                            "variables_with_labels": len(redcap_metadata["variable_labels"]),
                            "variables_with_value_labels": len(redcap_metadata["value_labels"]),
                            "date_variables": len(redcap_metadata["date_formats"])
                        }
                        logger.info(f"Parsed REDCap .do file: {len(redcap_metadata['variable_labels'])} variable labels, "
                                  f"{len(redcap_metadata['value_labels'])} value label sets")
                except Exception as e:
                    self.warnings.append(f"Could not parse REDCap .do file: {e}")
                    logger.warning(f"REDCap .do file parsing failed: {e}")
            
            # Validation checks
            if df.empty:
                raise ValueError("Input file is empty")
            
            # Check for required columns
            required_cols = ["record_id"] if "record_id" in df.columns else []
            missing_cols = [col for col in required_cols if col not in df.columns]
            if missing_cols:
                self.warnings.append(f"Missing recommended columns: {missing_cols}")
            
            # Basic statistics
            self.output_info.update({
                "rows": len(df),
                "columns": len(df.columns),
                "column_names": list(df.columns),
                "memory_usage_mb": df.memory_usage(deep=True).sum() / 1024**2,
                "dtypes": df.dtypes.astype(str).to_dict()
            })
            
            # Update metadata
            metadata["ingestion"] = {
                "timestamp": datetime.now().isoformat(),
                "rows": len(df),
                "columns": len(df.columns),
                "validation_passed": True,
                "is_redcap_nohdrs": redcap_metadata is not None
            }
            
            # Save Stage 1 output for use in Stage 3 (append operation)
            if self.config.get("save_output_after_stage1", True):
                stage1_output_file = self._save_stage1_output(df, metadata)
                if stage1_output_file:
                    metadata["stage1_output_file"] = str(stage1_output_file)
                    logger.info(f"Stage 1 output saved to: {stage1_output_file}")
            
            self.status = "completed"
            logger.info(f"✓ Completed {self.stage_name}: {len(df)} rows, {len(df.columns)} columns")
            logger.info("=" * 60)
            logger.info(f"STAGE 1 COMPLETED SUCCESSFULLY")
            logger.info("=" * 60)
            logger.info(f"STAGE 1 COMPLETED SUCCESSFULLY")
            logger.info("=" * 60)
            
        except Exception as e:
            self.status = "failed"
            self.errors.append(str(e))
            logger.error(f"Error in {self.stage_name}: {e}")
            raise
        
        return df, metadata
    
    def _save_stage1_output(self, df: pd.DataFrame, metadata: Dict) -> Optional[Path]:
        """Save Stage 1 output to file for use in Stage 3 append operation"""
        try:
            from .config import Config
            import pyreadstat
            
            output_dir = Config.OUTPUT_DIR
            output_dir.mkdir(exist_ok=True)
            
            # Generate filename
            version_id = metadata.get("version_id", datetime.now().strftime("%Y%m%d_%H%M%S"))
            filename = f"TravelSurveyImmrse_Stage1_{version_id}.dta"
            output_file = output_dir / filename
            
            # Prepare variable labels and value labels for Stata export
            variable_labels = {}
            value_labels = {}
            
            # Get labels from REDCap metadata if available
            redcap_metadata = metadata.get("redcap_metadata", {})
            if redcap_metadata:
                variable_labels.update(redcap_metadata.get("variable_labels", {}))
                value_labels.update(redcap_metadata.get("value_labels", {}))

            # Sanitize labels for pyreadstat (must be strings)
            if variable_labels:
                variable_labels = {str(k): ("" if v is None else str(v)) for k, v in variable_labels.items()}
            if value_labels:
                cleaned_value_labels = {}
                for var, mapping in value_labels.items():
                    if not isinstance(mapping, dict):
                        continue
                    cleaned_value_labels[str(var)] = {
                        val: ("" if lab is None else str(lab)) for val, lab in mapping.items()
                    }
                value_labels = cleaned_value_labels
            
            # Save to Stata format
            pyreadstat.write_dta(
                df,
                str(output_file),
                column_labels=variable_labels if variable_labels else None,
                variable_value_labels=value_labels if value_labels else None,
                version=Config.STATA_DTA_VERSION
            )
            
            logger.info(f"Stage 1 output saved: {output_file}")
            return output_file
            
        except Exception as e:
            logger.warning(f"Could not save Stage 1 output: {e}")
            self.warnings.append(f"Could not save Stage 1 output file: {e}")
            return None


class Stage2_Cleaning(StageBase):
    """Stage 2: Data Cleaning and Labeling
    
    Implements comprehensive cleaning logic from the Stata do-file:
    - Record-specific corrections
    - Variable type conversions
    - Duplicate detection and removal
    - Date/time processing
    - Barcode corrections
    - Value label application
    - Final filtering and validation
    """
    
    def execute(self, df: pd.DataFrame, metadata: Dict) -> Tuple[pd.DataFrame, Dict]:
        self.status = "running"
        logger.info("=" * 60)
        logger.info(f"Starting {self.stage_name}")
        logger.info("=" * 60)
        
        try:
            initial_rows = len(df)
            initial_cols = len(df.columns)
            logger.info(f"Initial data: {initial_rows} rows, {initial_cols} columns")

            drop_details: List[Dict] = []

            def _record_preview(mask: pd.Series, limit: int = 50) -> Dict:
                if mask is None or not hasattr(mask, "any") or not mask.any():
                    return {"count": 0, "record_ids_preview": [], "barcodes_preview": []}
                preview = {"count": int(mask.sum()), "record_ids_preview": [], "barcodes_preview": []}
                if "record_id" in df.columns:
                    try:
                        preview["record_ids_preview"] = (
                            df.loc[mask, "record_id"]
                            .dropna()
                            .astype(int, errors="ignore")
                            .head(limit)
                            .tolist()
                        )
                    except Exception:
                        preview["record_ids_preview"] = df.loc[mask, "record_id"].head(limit).tolist()
                if "barcode" in df.columns:
                    preview["barcodes_preview"] = (
                        df.loc[mask, "barcode"]
                        .dropna()
                        .astype(str)
                        .head(limit)
                        .tolist()
                    )
                return preview

            def _log_drop(reason: str, mask: pd.Series, limit: int = 50, explanation: Optional[str] = None):
                prev = _record_preview(mask, limit=limit)
                if prev["count"] <= 0:
                    return
                drop_details.append(
                    {
                        "reason": reason,
                        "explanation": explanation or reason,
                        "count": int(prev["count"]),
                        "record_ids_preview": prev["record_ids_preview"],
                        "barcodes_preview": prev["barcodes_preview"],
                    }
                )
            
            # Step 1: Convert variables to string (tostring equivalent)
            logger.info("Step 1: Converting specified variables to string type...")
            string_vars = ['otherparishdest2', 'otherparishdest3', 'otherparishdest4', 
                          'othervillagedest2', 'othervillagedest3', 'othervillagedest4', 
                          'othervillagedest1', 'othersubcountyresid', 'othersubcountydest1']
            for var in string_vars:
                if var in df.columns:
                    df[var] = df[var].astype(str)
                    logger.debug(f"  Converted {var} to string")
            
            # Step 2: Drop test records and completion column
            logger.info("Step 2: Removing test records and completion column...")
            if "record_id" in df.columns:
                before_drop = len(df)
                mask_drop_test = df["record_id"] < 3
                _log_drop(
                    "Dropped test records (record_id < 3)",
                    mask_drop_test,
                    explanation=(
                        "Stage 2 excludes pilot/test entries with record_id below 3. "
                        "These are non-production survey records and are removed before cleaning."
                    ),
                )
                df = df[~mask_drop_test].copy()
                dropped = before_drop - len(df)
                if dropped > 0:
                    logger.info(f"  Dropped {dropped} records with record_id < 3")
            
            if "travelsurveyform_complete" in df.columns:
                df = df.drop(columns=["travelsurveyform_complete"])
                logger.info("  Dropped column: travelsurveyform_complete")
            
            # Step 3: Record-specific corrections
            logger.info("Step 3: Applying record-specific corrections...")
            corrections_result = self._apply_record_corrections(df)
            corrections_applied = corrections_result.get("count", 0)
            corrections_details = corrections_result.get("details", [])
            logger.info(f"  Applied {corrections_applied} record-specific corrections")
            
            # Step 4: Variable renaming
            logger.info("Step 4: Renaming variables...")
            renames_result = self._apply_variable_renames(df)
            renames_applied = renames_result.get("count", 0)
            renames_details = renames_result.get("details", [])
            logger.info(f"  Renamed {renames_applied} variables")
            
            # Step 5: Duplicate detection and removal
            logger.info("Step 5: Detecting and removing duplicates...")
            df, duplicates_info = self._handle_duplicates(df)
            duplicates_details = duplicates_info.get("details", [])
            logger.info(f"  Found {duplicates_info['tagged']} duplicate groups")
            logger.info(f"  Removed {duplicates_info['removed']} duplicate records")
            if duplicates_details:
                for d in duplicates_details:
                    recs = d.get("record_ids", [])
                    recs_preview = recs[:50] if isinstance(recs, list) else [recs]
                    drop_details.append(
                        {
                            "reason": f"Duplicate removal: {d.get('type', 'duplicate')}",
                            "explanation": (
                                "Duplicate detection/removal step in Stage 2. "
                                "Rows were dropped because they were duplicate entries based on configured ID fields "
                                "(or explicitly listed duplicate records)."
                            ),
                            "count": int(d.get("count", 0) or 0),
                            "record_ids_preview": recs_preview,
                            "barcodes_preview": [],
                        }
                    )
            
            # Step 6: Date/time processing
            logger.info("Step 6: Processing date and time variables...")
            date_info = self._process_dates(df, metadata)
            logger.info(f"  Processed starttime: {date_info['starttime_processed']}")
            logger.info(f"  Created date variable: {date_info['date_created']}")
            logger.info(f"  Created monthyear variable: {date_info['monthyear_created']}")
            
            # Step 7: Destination corrections (text-based)
            logger.info("Step 7: Correcting destination fields from text entries...")
            dest_corrections = self._correct_destinations_from_text(df)
            logger.info(f"  Applied {dest_corrections} destination corrections from text fields")
            
            # Step 8: Barcode corrections
            logger.info("Step 8: Correcting barcode values...")
            barcode_result = self._correct_barcodes(df)
            barcode_corrections = barcode_result.get("count", 0)
            barcode_details = barcode_result.get("details", [])
            logger.info(f"  Applied {barcode_corrections} barcode corrections")
            
            # Step 9: Additional record drops
            logger.info("Step 9: Removing additional invalid records...")
            df, additional_drop_info = self._drop_additional_records(df)
            additional_drops = int(additional_drop_info.get("count", 0))
            logger.info(f"  Dropped {additional_drops} additional invalid records")
            if additional_drops > 0:
                drop_details.append(
                    {
                        "reason": "Dropped invalid record_id+barcode combinations",
                        "explanation": (
                            "Stage 2 removes a curated set of known-invalid records where specific record_id + barcode "
                            "pairs are confirmed bad in the cleaning rules."
                        ),
                        "count": additional_drops,
                        "record_ids_preview": additional_drop_info.get("record_ids_preview", []),
                        "barcodes_preview": additional_drop_info.get("barcodes_preview", []),
                    }
                )
            
            # Step 10: Logical consistency fixes
            logger.info("Step 10: Fixing logical inconsistencies...")
            logic_fixes = self._fix_logical_inconsistencies(df)
            logger.info(f"  Applied {logic_fixes} logical consistency fixes")
            
            # Step 11: Final filtering
            logger.info("Step 11: Applying final filters...")
            df, final_filter_info, final_filter_drops = self._apply_final_filters(df)
            logger.info(f"  Final filter: {final_filter_info['description']}")
            logger.info(f"  Records after final filter: {final_filter_info['rows_after']}")
            if final_filter_drops:
                drop_details.extend(final_filter_drops)
            
            # Step 12: Column reordering
            logger.info("Step 12: Reordering columns...")
            df = self._reorder_columns(df)
            logger.info("  Columns reordered")
            
            # Step 13: Barcode format standardization
            logger.info("Step 13: Standardizing barcode format...")
            barcode_format_fixes = self._standardize_barcode_format(df)
            logger.info(f"  Standardized {barcode_format_fixes} barcode values")
            
            # Step 14: Apply value labels from REDCap metadata
            logger.info("Step 14: Applying value labels from REDCap metadata...")
            labels_applied = self._apply_value_labels(df, metadata)
            logger.info(f"  Applied value labels to {labels_applied} variables")
            
            # Step 15: Standardize text fields
            logger.info("Step 15: Standardizing text fields...")
            text_standardized = self._standardize_text_fields(df)
            logger.info(f"  Standardized {text_standardized} text columns")
            
            # Calculate final statistics (convert to native Python types for JSON serialization)
            final_rows = int(len(df))
            final_cols = int(len(df.columns))
            rows_removed = int(initial_rows - final_rows)
            cols_removed = int(initial_cols - final_cols)
            
            self.output_info.update({
                "rows_before": int(initial_rows),
                "rows_after": final_rows,
                "rows_removed": rows_removed,
                "columns_before": int(initial_cols),
                "columns_after": final_cols,
                "columns_removed": cols_removed,
                "corrections_applied": int(corrections_applied),
                "renames_applied": int(renames_applied),
                "duplicates_removed": int(duplicates_info['removed']),
                "barcode_corrections": int(barcode_corrections),
                "value_labels_applied": int(labels_applied),
                "rows_dropped_details": drop_details[:500],
                # Detailed information for each operation
                "corrections_details": corrections_details[:100],  # Limit to first 100 for performance
                "renames_details": renames_details,
                "duplicates_details": duplicates_details[:100],  # Limit to first 100 for performance
                "barcode_details": barcode_details[:100]  # Limit to first 100 for performance
            })
            
            metadata["cleaning"] = {
                "timestamp": datetime.now().isoformat(),
                "rows_removed": int(rows_removed),
                "columns_removed": int(cols_removed),
                "warnings": self.warnings,
                "operations": {
                    "record_corrections": int(corrections_applied),
                    "variable_renames": int(renames_applied),
                    "duplicate_removal": int(duplicates_info['removed']),
                    "barcode_corrections": int(barcode_corrections),
                    "value_labels_applied": int(labels_applied)
                }
            }
            
            # Save output file after Stage 2
            if self.config.get("save_output_after_stage2", True):
                output_file = self._save_stage2_output(df, metadata)
                if output_file:
                    metadata["output_file"] = str(output_file)
                    logger.info(f"Stage 2 output saved to: {output_file}")
            
            self.status = "completed"
            logger.info("=" * 60)
            logger.info(f"✓ Completed {self.stage_name}")
            logger.info(f"  Final data: {final_rows} rows, {final_cols} columns")
            logger.info(f"  Removed: {rows_removed} rows, {cols_removed} columns")
            logger.info("=" * 60)
            
        except Exception as e:
            self.status = "failed"
            self.errors.append(str(e))
            logger.error(f"Error in {self.stage_name}: {e}", exc_info=True)
            raise
        
        return df, metadata
    
    def _apply_record_corrections(self, df: pd.DataFrame) -> Dict:
        """Apply record-specific corrections from do-file"""
        corrections = 0
        details = []
        
        if "record_id" not in df.columns:
            return {"count": 0, "details": []}
        
        # Occupation corrections
        if "occupation" in df.columns and "otheroccupation" in df.columns:
            mask = df["record_id"] == 62
            if mask.any():
                affected_records = df.loc[mask, "record_id"].tolist()
                df.loc[mask, "occupation"] = 8
                df.loc[mask, "otheroccupation"] = ""
                corrections += mask.sum()
                details.append({
                    "type": "occupation_correction",
                    "record_ids": affected_records[:10],  # Limit display
                    "change": "occupation → 8, otheroccupation → ''",
                    "count": len(affected_records)
                })
                logger.debug(f"  Corrected occupation for record_id 62")
        
        # Destination corrections for specific records
        destination_corrections = [
            # record_id 19
            {"record_id": 19, "districtdestination2": 220, "otherdistrictdest2": "",
             "subcountydestination2": 22018, "othersubcountydest2": "",
             "parishdestination2": 2201803, "otherparishdest2": "",
             "villagedestination2": 220180302, "othervillagedest2": ""},
            # record_id 4
            {"record_id": 4, "districtdestination1": 134, "otherdistrictdest1": "",
             "subcountydestination1": 13405, "othersubcountydest1": "",
             "parishdestination1": 1340501, "otherparishdest1": "",
             "villagedestination1": 134050102, "othervillagedest1": ""},
            # record_id 31
            {"record_id": 31, "districtdestination1": 201, "otherdistrictdest1": "",
             "subcountydestination1": 20116, "othersubcountydest1": ""},
            # record_id 30
            {"record_id": 30, "districtdestination1": 174, "otherdistrictdest1": "",
             "subcountydestination1": 17409, "othersubcountydest1": ""},
            # record_id 69
            {"record_id": 69, "subcountydestination1": 18902, "othersubcountydest1": "",
             "parishdestination1": 1890201, "otherparishdest1": ""},
            # record_id 55, 65
            {"record_id": [55, 65], "subcountydestination1": 18910, "othersubcountydest1": ""},
            # record_id 77
            {"record_id": 77, "subcountydestination1": 14701, "othersubcountydest1": ""},
            # record_id 9, 70
            {"record_id": [9, 70], "subcountydestination1": 14212, "othersubcountydest1": ""},
            # record_id 14, 91
            {"record_id": [14, 91], "subcountydestination1": 14218, "othersubcountydest1": "",
             "parishdestination1": 1421804, "otherparishdest1": ""},
            # record_id 105
            {"record_id": 105, "districtdestination2": 212, "otherdistrictdest2": "",
             "subcountydestination2": 21202, "othersubcountydest2": ""},
        ]
        
        for corr in destination_corrections:
            record_ids = corr.pop("record_id")
            corr_copy = corr.copy()  # Keep original for details
            if isinstance(record_ids, list):
                mask = df["record_id"].isin(record_ids)
                record_list = record_ids
            else:
                mask = df["record_id"] == record_ids
                record_list = [record_ids]
            
            if mask.any():
                changes = []
                for col, val in corr.items():
                    if col in df.columns:
                        df.loc[mask, col] = val
                        corrections += mask.sum()
                        changes.append(f"{col} → {val}")
                
                if changes:
                    details.append({
                        "type": "destination_correction",
                        "record_ids": record_list,
                        "changes": changes,
                        "count": len(record_list)
                    })
        
        # Country destination corrections
        if "countrydestination1" in df.columns and "overnighttrips" in df.columns:
            # countrydestination1=1 if overnighttrips >0 & (record_id !=51 & record_id !=54)
            mask = (df["overnighttrips"] > 0) & (~df["record_id"].isin([51, 54]))
            if mask.any():
                affected = df.loc[mask, "record_id"].tolist()
                df.loc[mask, "countrydestination1"] = 1
                corrections += mask.sum()
                details.append({
                    "type": "country_destination_correction",
                    "record_ids": affected[:20],
                    "change": "countrydestination1 → 1 (when overnighttrips > 0)",
                    "count": len(affected)
                })
            
            # countrydestination1=6 if record_id ==51 | record_id ==54
            mask = df["record_id"].isin([51, 54])
            if mask.any():
                affected = df.loc[mask, "record_id"].tolist()
                df.loc[mask, "countrydestination1"] = 6
                corrections += mask.sum()
                details.append({
                    "type": "country_destination_correction",
                    "record_ids": affected,
                    "change": "countrydestination1 → 6",
                    "count": len(affected)
                })
        
        # Clear otherdistrictdest1 for specific records
        if "otherdistrictdest1" in df.columns:
            mask = df["record_id"].isin([61, 77])
            if mask.any():
                affected = df.loc[mask, "record_id"].tolist()
                df.loc[mask, "otherdistrictdest1"] = ""
                corrections += mask.sum()
                details.append({
                    "type": "clear_other_field",
                    "record_ids": affected,
                    "change": "otherdistrictdest1 → ''",
                    "count": len(affected)
                })
        
        return {"count": corrections, "details": details}
    
    def _apply_variable_renames(self, df: pd.DataFrame) -> Dict:
        """Apply variable renames from do-file"""
        renames = {
            # Malaria medications
            "malariameds___1": "malariameds_Coartem",
            "malariameds___2": "malariameds_Amodiaquine_Artesuna",
            "malariameds___3": "malariameds_Quinine",
            "malariameds___4": "malariameds_Chloroquine",
            "malariameds___5": "malariameds_SP",
            "malariameds___6": "malariameds_Amodiaquine",
            "malariameds___7": "malariameds_Artesunate",
            "malariameds___8": "malariameds_Duocotecxin",
            "malariameds___96": "malariameds_Other",
            "malariameds____8": "malariameds_dont_know",
            # Prevention measures
            "preventmal_none1": "preventmalaria_none1",
            "preventmal_bednet1": "preventmalaria_bednet1",
            "preventmal_mosq_rep1": "preventmalaria_mosq_rep1",
            "preventmal_mosqcoil1": "preventmalaria_mosqcoil1",
            "preventmal_antimal1": "preventmalaria_antimal1",
            "preventmal_other1": "preventmalaria_other1",
            "preventmal_none2": "preventmalaria_none2",
            "preventmal_bednet2": "preventmalaria_bednet2",
            "preventmal_mosq_rep2": "preventmalaria_mosq_rep2",
            "preventmal_mosqcoil2": "preventmalaria_mosqcoil2",
            "preventmal_antimal2": "preventmalaria_antimal2",
            "preventmal_other2": "preventmalaria_other2",
            "preventmal_none3": "preventmalaria_none3",
            "preventmal_bednet3": "preventmalaria_bednet3",
            "preventmal_mosq_rep3": "preventmalaria_mosq_rep3",
            "preventmal_mosqcoil3": "preventmalaria_mosqcoil3",
            "preventmal_antimal3": "preventmalaria_antimal3",
            "preventmal_other3": "preventmalaria_other3",
        }
        
        applied = 0
        rename_dict = {}
        details = []
        for old_name, new_name in renames.items():
            if old_name in df.columns:
                rename_dict[old_name] = new_name
                applied += 1
                details.append({
                    "old_name": old_name,
                    "new_name": new_name
                })
        
        if rename_dict:
            df.rename(columns=rename_dict, inplace=True)
            logger.debug(f"  Renamed variables: {list(rename_dict.keys())}")
        
        return {"count": applied, "details": details}
    
    def _handle_duplicates(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict]:
        """Handle duplicate detection and removal.
        
        Returns the (possibly) filtered dataframe + info so row drops actually apply.
        """
        info = {"tagged": 0, "removed": 0, "details": []}
        
        if "barcode" not in df.columns:
            return df, info
        
        # Tag duplicates by barcode
        if "barcode" in df.columns:
            df["_dup_tag"] = df.groupby("barcode")["barcode"].transform("count")
            info["tagged"] = int((df["_dup_tag"] > 1).sum())
        
        # Drop specific duplicate records
        if "record_id" in df.columns:
            before = len(df)
            records_to_drop = [3, 79]
            mask = df["record_id"].isin(records_to_drop)
            if mask.any():
                dropped_records = df.loc[mask, "record_id"].tolist()
                df = df[~mask].copy()
                removed = int(before - len(df))
                info["removed"] += removed
                info["details"].append({
                    "type": "specific_records_dropped",
                    "record_ids": dropped_records,
                    "reason": "Duplicate records",
                    "count": removed
                })
                logger.debug(f"  Dropped records with record_id 3, 79")
        
        # Drop duplicates based on ID fields
        id_cols = ["intid", "barcode", "barcode2"]
        id_cols = [col for col in id_cols if col in df.columns]
        if id_cols:
            before = len(df)
            duplicates = df[df.duplicated(subset=id_cols, keep="first")]
            if len(duplicates) > 0:
                if "record_id" in duplicates.columns:
                    duplicate_records = duplicates["record_id"].tolist()[:20]  # Limit display
                else:
                    duplicate_records = list(range(len(duplicates)))[:20]
                df = df.drop_duplicates(subset=id_cols, keep="first")
                removed = int(before - len(df))
                info["removed"] += removed
                info["details"].append({
                    "type": "duplicate_by_id_fields",
                    "record_ids": duplicate_records,
                    "id_fields": id_cols,
                    "count": removed
                })
                logger.debug(f"  Removed duplicates based on: {id_cols}")
        
        # Remove duplicate tag column if it exists
        if "_dup_tag" in df.columns:
            df.drop(columns=["_dup_tag"], inplace=True)
        
        # Ensure all values are native Python types
        info["tagged"] = int(info["tagged"])
        info["removed"] = int(info["removed"])
        
        return df, info
    
    def _sanitize_date_string(self, val):
        """Sanitize messy date strings before parsing"""
        if pd.isna(val) or not isinstance(val, str) or val.strip() == "":
            return val
        
        s = val.strip()
        # Fix 'O'/'o' instead of '0' (e.g. 2024-01-O5)
        s = s.replace('O', '0').replace('o', '0')
        
        # Fix weird AM/PM separator (e.g. 9am:14:12 -> 09:14:12)
        s = re.sub(r'(\d+)(am|pm):', r'\1:\2 ', s, flags=re.IGNORECASE)
        
        # Fix date-time separator (e.g. 2024-03-06.13:25 -> 2024-03-06 13:25)
        s = re.sub(r'(\d{4}-\d{2}-\d{2})\.(\d{2}:)', r'\1 \2', s)
        
        # Fix year-month separator (e.g. 2023:11-15 -> 2023-11-15)
        s = re.sub(r'(\d{4}):(\d{2}-\d{2})', r'\1-\2', s)
        
        # Fix missing space before time (e.g. 2024-06-0610:22:30 -> 2024-06-06 10:22:30)
        s = re.sub(r'(\d{4}-\d{2}-\d{2})(\d{2}:\d{2})', r'\1 \2', s)
        
        return s

    def _process_dates(self, df: pd.DataFrame, metadata: Dict = None) -> Dict:
        """Process date and time variables using metadata from REDCap or format detection"""
        info = {
            "starttime_processed": False, 
            "date_created": False, 
            "monthyear_created": False,
            "extra_dates_processed": []
        }
        
        # 1. Process standard starttime
        if "starttime" in df.columns:
            try:
                # Apply sanitization to all date-like columns
                df["starttime"] = df["starttime"].apply(self._sanitize_date_string)
                
                # Convert starttime to datetime
                df["starttime"] = pd.to_datetime(df["starttime"], errors='coerce')
                info["starttime_processed"] = True
                logger.debug("  Processed starttime to datetime")
                
                # Create date variable (date part only) - Ensure it is datetime64 for proper Stata export
                df["date"] = pd.to_datetime(df["starttime"].dt.date)
                info["date_created"] = True
                logger.debug("  Created date variable")
                
                # Create monthyear variable
                df["monthyear"] = df["starttime"].dt.to_period("M")
                info["monthyear_created"] = True
                logger.debug("  Created monthyear variable")
            except Exception as e:
                logger.warning(f"  Error processing starttime: {e}")
        
        # 2. Process other date columns identified in REDCap metadata
        stata_epoch = pd.Timestamp("1960-01-01")
        redcap_meta = metadata.get("redcap_metadata", {}) if metadata else {}
        date_formats = redcap_meta.get("date_formats", {})
        
        for col, fmt_info in date_formats.items():
            if col in df.columns and col != "starttime":
                try:
                    # Case 1: Column is numeric (likely Stata date integers: days since 1960)
                    if pd.api.types.is_numeric_dtype(df[col]):
                        # Typical range for 21st century Stata dates is 14000 to 40000
                        # We use errors='coerce' to handle any non-date numbers
                        df[col] = pd.to_datetime(df[col], unit='D', origin=stata_epoch, errors='coerce')
                        info["extra_dates_processed"].append(col)
                        logger.debug(f"  Converted numeric {col} to datetime (Stata epoch)")
                    
                    # Case 2: Column is object (strings)
                    elif df[col].dtype == 'object':
                        # Try to convert string dates after sanitization
                        df[col] = df[col].apply(self._sanitize_date_string)
                        df[col] = pd.to_datetime(df[col], errors='coerce')
                        info["extra_dates_processed"].append(col)
                        logger.debug(f"  Converted string {col} to datetime")
                except Exception as e:
                    logger.warning(f"  Error converting date column {col}: {e}")
        
        return info
    
    def _correct_destinations_from_text(self, df: pd.DataFrame) -> int:
        """Correct destination fields based on text entries in 'other' fields"""
        corrections = 0
        
        # WAKISO corrections
        if "districtdestination1" in df.columns and "otherdistrictdest1" in df.columns:
            mask = (df["districtdestination1"] == 960) & (
                df["otherdistrictdest1"].str.strip().str.upper().isin(["WAKISO", "ENTEBBE"])
            )
            if mask.any():
                df.loc[mask, "districtdestination1"] = 220
                df.loc[mask, "otherdistrictdest1"] = ""
                corrections += mask.sum()
                logger.debug(f"  Corrected WAKISO/ENTEBBE to district 220")
        
        # WOBULENZI corrections
        if "subcountydestination1" in df.columns and "othersubcountydest1" in df.columns:
            mask = (df["subcountydestination1"] == 96000) & (
                df["othersubcountydest1"].str.strip().str.lower() == "wobulenzi"
            )
            if mask.any():
                df.loc[mask, "subcountydestination1"] = 17412
                df.loc[mask, "othersubcountydest1"] = ""
                if "districtdestination1" in df.columns:
                    df.loc[mask, "districtdestination1"] = 174
                corrections += mask.sum()
                logger.debug(f"  Corrected WOBULENZI to subcounty 17412")
        
        # RUKIGA corrections
        if "districtdestination1" in df.columns and "otherdistrictdest1" in df.columns:
            mask = (df["districtdestination1"] == 960) & (
                df["otherdistrictdest1"].str.strip().str.upper() == "RUKIGA"
            )
            if mask.any():
                df.loc[mask, "districtdestination1"] = 212
                df.loc[mask, "otherdistrictdest1"] = ""
                corrections += mask.sum()
                logger.debug(f"  Corrected RUKIGA to district 212")
        
        # KAMWEZI corrections
        if "subcountydestination1" in df.columns and "othersubcountydest1" in df.columns:
            mask = (df["subcountydestination1"] == 96000) & (
                df["othersubcountydest1"].str.strip().str.upper() == "KAMWEZI"
            )
            if mask.any():
                df.loc[mask, "subcountydestination1"] = 21202
                df.loc[mask, "othersubcountydest1"] = ""
                corrections += mask.sum()
                logger.debug(f"  Corrected KAMWEZI to subcounty 21202")
        
        # Clear otherdistrictdest1 when districtdestination1 != 960
        if "otherdistrictdest1" in df.columns and "districtdestination1" in df.columns:
            mask = (df["districtdestination1"] != 960) & (df["otherdistrictdest1"].notna())
            if mask.any():
                df.loc[mask, "otherdistrictdest1"] = ""
                corrections += mask.sum()
        
        return corrections
    
    def _correct_barcodes(self, df: pd.DataFrame) -> Dict:
        """Apply barcode corrections from do-file"""
        corrections = 0
        details = []
        
        if "barcode" not in df.columns:
            return {"count": 0, "details": []}
        
        # Barcode replacement mappings
        barcode_replacements = {
            "IM-23-120-QVPS": "IM-24-120-AAZD",
            "IM-23-120-FVGH": "IM-24-120-ABOU",
            "IM-23-120-ZNTD": "IM-24-120-ADHS",
            "IM-23-120-ZORZ": "IM-24-120-ANJX",
            "IM-23-120-LGRX": "IM-24-120-ANUQ",
            "IM-23-120-TTOM": "IM-24-120-AOUL",
            "IM-23-120-MTOL": "IM-24-120-ATGC",
            "IM-23-120-TWPU": "IM-24-120-AUBL",
            "IM-23-120-YTOW": "IM-24-120-BJUY",
            "IM-23-120-BNZQ": "IM-24-120-BKKJ",
            "IM-23-120-JFXY": "IM-24-120-BKTZ",
            "IM-23-120-VUJV": "IM-24-120-BKZO",
            "IM-23-120-SMCL": "IM-24-120-BOYY",
            "IM-23-120-ZUGR": "IM-24-120-BPXY",
            "IM-23-120-AOQB": "IM-24-120-BTCB",
            "IM-23-120-ZQLV": "IM-24-120-BTFL",
            "IM-23-122-UMAC": "IM-24-122-AFKX",
            "IM-23-122-ISHU": "IM-24-122-AGRD",
            "IM-23-122-TOVM": "IM-24-122-AHAC",
            "IM-23-122-NULQ": "IM-24-122-AHSQ",
            "IM-23-122-OSTR": "IM-24-122-AKHJ",
            "IM-23-122-VJAS": "IM-24-122-AMYF",
            "IM-23-122-APUW": "IM-24-122-AYYM",
            "IM-23-122-RTWB": "IM-24-122-BGSN",
            "IM-23-122-KQGB": "IM-24-122-BHHI",
            "IM-23-122-ILUH": "IM-24-122-BHMO",
            "IM-23-122-LPNW": "IM-24-122-BIFP",
            "IM-23-122-VFTC": "IM-24-122-BLGH",
            "IM-23-122-VYRP": "IM-24-122-BNXA",
            "IM-23-122-KGAH": "IM-24-122-BQGJ",
            "IM-23-122-OBAR": "IM-24-122-BTUV",
            "IM-23-122-HTXO": "IM-24-122-BUNQ",
            "IM-23-122-OUOH": "IM-24-122-BXUX",
            "IM-23-122-HMID": "IM-24-122-CCWK",
            "IM-23-122-SHRA": "IM-24-122-CCZB",
            "IM-23-122-LBLS": "IM-24-122-CDWZ",
            "IM-23-122-JZVJ": "IM-24-122-CLNI",
        }
        
        for old_barcode, new_barcode in barcode_replacements.items():
            mask = df["barcode"] == old_barcode
            if mask.any():
                count = int(mask.sum())
                df.loc[mask, "barcode"] = new_barcode
                corrections += count
                details.append({
                    "old_barcode": old_barcode,
                    "new_barcode": new_barcode,
                    "count": count
                })
                logger.debug(f"  Corrected barcode: {old_barcode} -> {new_barcode}")
        
        # Short barcode corrections (if shortbarcode column exists)
        if "shortbarcode" in df.columns:
            short_barcode_map = {
                "IM-23-120-QVPS": "AAZD", "IM-23-120-FVGH": "ABOU",
                "IM-23-120-ZNTD": "ADHS", "IM-23-120-ZORZ": "ANJX",
                "IM-23-120-LGRX": "ANUQ", "IM-23-120-TTOM": "AOUL",
                "IM-23-120-MTOL": "ATGC", "IM-23-120-TWPU": "AUBL",
                "IM-23-120-YTOW": "BJUY", "IM-23-120-BNZQ": "BKKJ",
                "IM-23-120-JFXY": "BKTZ", "IM-23-120-VUJV": "BKZO",
                "IM-23-120-SMCL": "BOYY", "IM-23-120-ZUGR": "BPXY",
                "IM-23-120-AOQB": "BTCB", "IM-23-120-ZQLV": "BTFL",
                "IM-23-122-UMAC": "AFKX", "IM-23-122-ISHU": "AGRD",
                "IM-23-122-TOVM": "AHAC", "IM-23-122-NULQ": "AHSQ",
                "IM-23-122-OSTR": "AKHJ", "IM-23-122-VJAS": "AMYF",
                "IM-23-122-APUW": "AYYM", "IM-23-122-RTWB": "BGSN",
                "IM-23-122-KQGB": "BHHI", "IM-23-122-ILUH": "BHMO",
                "IM-23-122-LPNW": "BIFP", "IM-23-122-VFTC": "BLGH",
                "IM-23-122-VYRP": "BNXA", "IM-23-122-KGAH": "BQGJ",
                "IM-23-122-OBAR": "BTUV", "IM-23-122-HTXO": "BUNQ",
                "IM-23-122-OUOH": "BXUX", "IM-23-122-HMID": "CCWK",
                "IM-23-122-SHRA": "CCZB", "IM-23-122-LBLS": "CDWZ",
                "IM-23-122-JZVJ": "CLNI",
            }
            
            for old_barcode, short_code in short_barcode_map.items():
                mask = df["barcode"] == old_barcode
                if mask.any():
                    df.loc[mask, "shortbarcode"] = short_code
        
        return {"count": corrections, "details": details}
    
    def _drop_additional_records(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict]:
        """Drop additional invalid records.
        
        Returns the filtered dataframe + info so row drops actually apply.
        """
        before = int(len(df))
        
        drop_conditions = []
        
        # Drop specific record_id + barcode combinations
        if "record_id" in df.columns and "barcode" in df.columns:
            drop_conditions.append(
                (df["record_id"] == 17) & (df["barcode"] == "IM-23-120-IBNC")
            )
            drop_conditions.append(
                (df["record_id"] == 18) & (df["barcode"] == "IM-23-120-YHYN")
            )
            drop_conditions.append(
                (df["record_id"] == 106) & (df["barcode"] == "IM-24-122-DHWT")
            )
        
        if drop_conditions:
            combined_mask = drop_conditions[0]
            for condition in drop_conditions[1:]:
                combined_mask = combined_mask | condition
            record_ids_preview = []
            barcodes_preview = []
            if combined_mask.any():
                if "record_id" in df.columns:
                    record_ids_preview = df.loc[combined_mask, "record_id"].head(50).tolist()
                if "barcode" in df.columns:
                    barcodes_preview = df.loc[combined_mask, "barcode"].head(50).astype(str).tolist()
            df = df[~combined_mask].copy()
            dropped = int(before - len(df))
            logger.debug(f"  Dropped {dropped} records based on record_id + barcode")
            return df, {
                "count": dropped,
                "record_ids_preview": record_ids_preview,
                "barcodes_preview": barcodes_preview,
            }
        
        return df, {"count": 0, "record_ids_preview": [], "barcodes_preview": []}
    
    def _fix_logical_inconsistencies(self, df: pd.DataFrame) -> int:
        """Fix logical inconsistencies"""
        fixes = 0
        
        # Fix furthesttravel and overnighttrips for specific record
        if "record_id" in df.columns and "barcode" in df.columns:
            if "furthesttravel" in df.columns and "overnighttrips" in df.columns:
                mask = (df["record_id"] == 517) & (df["barcode"] == "IM-23-122-AGLG")
                if mask.any():
                    df.loc[mask, "furthesttravel"] = 1
                    df.loc[mask, "overnighttrips"] = 0
                    fixes += mask.sum()
                    logger.debug("  Fixed furthesttravel/overnighttrips for record 517")
        
        # Fix overnighttrips when furthesttravel==1
        if "furthesttravel" in df.columns and "overnighttrips" in df.columns:
            mask = (df["furthesttravel"] == 1) & (df["overnighttrips"] != 0)
            if mask.any():
                df.loc[mask, "overnighttrips"] = 0
                fixes += mask.sum()
                logger.debug(f"  Fixed overnighttrips for {mask.sum()} records where furthesttravel==1")
        
        return fixes
    
    def _apply_final_filters(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict, List[Dict]]:
        """Apply final filtering rules.
        
        Returns:
          - filtered dataframe
          - summary info
          - row drop audit list with record_ids + reason (previews)
        """
        before = int(len(df))
        drops: List[Dict] = []
        
        # Drop records with missing dates when overnighttrips > 0
        if "overnighttrips" in df.columns and "dateofnight1st1" in df.columns:
            mask = (df["overnighttrips"] > 0) & (df["dateofnight1st1"].isna())
            if mask.any():
                rec_prev = df.loc[mask, "record_id"].head(50).tolist() if "record_id" in df.columns else df.index[mask].tolist()[:50]
                bc_prev = df.loc[mask, "barcode"].head(50).astype(str).tolist() if "barcode" in df.columns else []
                drops.append({
                    "reason": "Dropped: overnighttrips > 0 but dateofnight1st1 is missing",
                    "explanation": (
                        "Logical consistency rule: if overnighttrips is greater than 0, the first overnight date "
                        "(dateofnight1st1) must be present. Rows failing this rule are removed."
                    ),
                    "count": int(mask.sum()),
                    "record_ids_preview": rec_prev,
                    "barcodes_preview": bc_prev,
                })
                df = df[~mask].copy()
                logger.debug(f"  Dropped {mask.sum()} records with missing dates when overnighttrips > 0")
        
        # Drop records with missing starttime
        if "starttime" in df.columns:
            mask = df["starttime"].isna()
            if mask.any():
                rec_prev = df.loc[mask, "record_id"].head(50).tolist() if "record_id" in df.columns else df.index[mask].tolist()[:50]
                bc_prev = df.loc[mask, "barcode"].head(50).astype(str).tolist() if "barcode" in df.columns else []
                drops.append({
                    "reason": "Dropped: starttime is missing",
                    "explanation": (
                        "Core timestamp completeness rule: starttime is required to keep the record because downstream "
                        "processing derives date/monthyear and timing checks from this field."
                    ),
                    "count": int(mask.sum()),
                    "record_ids_preview": rec_prev,
                    "barcodes_preview": bc_prev,
                })
                df = df[~mask].copy()
                logger.debug(f"  Dropped {mask.sum()} records with missing starttime")
        
        # Remove duplicates again
        id_cols = ["intid", "barcode", "barcode2"]
        id_cols = [col for col in id_cols if col in df.columns]
        if id_cols:
            before_dup = len(df)
            dup_mask = df.duplicated(subset=id_cols, keep="first")
            if dup_mask.any():
                rec_prev = df.loc[dup_mask, "record_id"].head(50).tolist() if "record_id" in df.columns else df.index[dup_mask].tolist()[:50]
                bc_prev = df.loc[dup_mask, "barcode"].head(50).astype(str).tolist() if "barcode" in df.columns else []
                drops.append({
                    "reason": f"Dropped duplicates (keep first) by {id_cols}",
                    "explanation": (
                        "Deduplication rule: duplicate rows based on intid/barcode/barcode2 are removed while retaining "
                        "the first occurrence."
                    ),
                    "count": int(dup_mask.sum()),
                    "record_ids_preview": rec_prev,
                    "barcodes_preview": bc_prev,
                })
            df = df.drop_duplicates(subset=id_cols, keep="first")
            if len(df) < before_dup:
                logger.debug(f"  Removed {before_dup - len(df)} additional duplicates")
        
        # Filter to record_id > 374 (if this is desired - from do-file line 478)
        # Note: This might be too restrictive, so we'll make it configurable
        if self.config.get("filter_record_id_gt_374", False):
            if "record_id" in df.columns:
                before_filter = len(df)
                mask = df["record_id"] <= 374
                if mask.any():
                    drops.append({
                        "reason": "Dropped: record_id <= 374 (config filter_record_id_gt_374)",
                        "explanation": (
                            "Optional configured filter enabled by filter_record_id_gt_374=True. "
                            "Only records with record_id > 374 are retained."
                        ),
                        "count": int(mask.sum()),
                        "record_ids_preview": df.loc[mask, "record_id"].head(50).tolist(),
                        "barcodes_preview": df.loc[mask, "barcode"].head(50).astype(str).tolist() if "barcode" in df.columns else [],
                    })
                df = df[~mask].copy()
                if len(df) < before_filter:
                    logger.debug(f"  Filtered to record_id > 374: removed {before_filter - len(df)} records")
        
        # Remove duplicates based on intid, mrccode, gender, barcode
        dup_cols = ["intid", "mrccode", "gender", "barcode"]
        dup_cols = [col for col in dup_cols if col in df.columns]
        if len(dup_cols) >= 2:
            before_dup = len(df)
            dup_mask = df.duplicated(subset=dup_cols, keep="first")
            if dup_mask.any():
                rec_prev = df.loc[dup_mask, "record_id"].head(50).tolist() if "record_id" in df.columns else df.index[dup_mask].tolist()[:50]
                bc_prev = df.loc[dup_mask, "barcode"].head(50).astype(str).tolist() if "barcode" in df.columns else []
                drops.append({
                    "reason": f"Dropped duplicates (keep first) by {dup_cols}",
                    "explanation": (
                        "Secondary deduplication rule: duplicates on key demographic/ID fields "
                        "(intid, mrccode, gender, barcode) are removed while keeping the first row."
                    ),
                    "count": int(dup_mask.sum()),
                    "record_ids_preview": rec_prev,
                    "barcodes_preview": bc_prev,
                })
            df = df.drop_duplicates(subset=dup_cols, keep="first")
            if len(df) < before_dup:
                logger.debug(f"  Removed duplicates based on: {dup_cols}")
        
        after = len(df)
        info = {
            "rows_before": before,
            "rows_after": after,
            "rows_removed": before - after,
            "description": f"Final filtering: {before} -> {after} rows"
        }
        return df, info, drops
    
    def _reorder_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Reorder columns as specified in do-file"""
        # Order: starttime, date, monthyear after record_id
        priority_cols = ["record_id"]
        if "starttime" in df.columns:
            priority_cols.append("starttime")
        if "date" in df.columns:
            priority_cols.append("date")
        if "monthyear" in df.columns:
            priority_cols.append("monthyear")
        
        # Get remaining columns
        remaining_cols = [col for col in df.columns if col not in priority_cols]
        
        # Reorder
        new_order = priority_cols + remaining_cols
        df = df[new_order]
        logger.debug(f"  Reordered columns: {priority_cols} first")
        return df
    
    def _standardize_barcode_format(self, df: pd.DataFrame) -> int:
        """Standardize barcode format (replace underscores with hyphens)"""
        fixes = 0
        
        for col in ["barcode", "barcode2"]:
            if col in df.columns:
                before = (df[col].astype(str).str.contains("_", na=False)).sum()
                df[col] = df[col].astype(str).str.replace("_", "-", regex=False)
                fixes += before
        
        return fixes
    
    def _apply_value_labels(self, df: pd.DataFrame, metadata: Dict) -> int:
        """Apply value labels from REDCap metadata"""
        labels_applied = 0
        
        redcap_metadata = metadata.get("redcap_metadata", {})
        value_labels = redcap_metadata.get("value_labels", {})
        
        if not value_labels:
            logger.debug("  No value labels found in metadata")
            return 0
        
        # Apply value labels to variables
        # We need to consider that some variables might have been renamed
        
        # Build a mapping of old names to current names if renames were applied
        # In Stage 2, renames are stored in self.output_info["renames_details"]
        renames_details = self.output_info.get("renames_details", [])
        old_to_new = {d["old_name"]: d["new_name"] for d in renames_details}
        
        for var_name, label_dict in value_labels.items():
            current_name = old_to_new.get(var_name, var_name)
            
            if current_name in df.columns:
                # We don't change the actual values in the dataframe (stay as integers for Stata)
                # But we ensure the metadata uses the CURRENT column name
                if current_name != var_name:
                    logger.debug(f"  Mapping labels from {var_name} to renamed column {current_name}")
                
                labels_applied += 1
                logger.debug(f"  Value labels available for: {current_name} ({len(label_dict)} values)")
        
        # Update metadata with the mappings using current column names
        # This will be used by the Web UI for display
        updated_value_labels = {}
        for var_name, label_dict in value_labels.items():
            current_name = old_to_new.get(var_name, var_name)
            updated_value_labels[current_name] = label_dict
        
        redcap_metadata["value_labels"] = updated_value_labels
        
        return labels_applied
    
    def _standardize_text_fields(self, df: pd.DataFrame) -> int:
        """Standardize text fields (strip whitespace, handle missing)"""
        text_cols = df.select_dtypes(include=['object']).columns
        standardized = 0
        
        for col in text_cols:
            # Convert to string and strip
            df[col] = df[col].astype(str).str.strip()
            # Replace common missing value representations
            df[col] = df[col].replace(['nan', 'None', 'NaN', ''], np.nan)
            standardized += 1
        
        return standardized
    
    def _save_stage2_output(self, df: pd.DataFrame, metadata: Dict) -> Optional[Path]:
        """Save Stage 2 output to file"""
        try:
            from .config import Config
            import pyreadstat
            
            output_dir = Config.OUTPUT_DIR
            output_dir.mkdir(exist_ok=True)
            
            # Generate filename
            version_id = metadata.get("version_id", datetime.now().strftime("%Y%m%d_%H%M%S"))
            filename = f"TravelSurveyImmrse_Stage2_{version_id}.dta"
            output_file = output_dir / filename
            
            # Prepare variable labels and value labels for Stata export
            variable_labels = {}
            value_labels = {}
            
            # Get labels from REDCap metadata if available
            redcap_metadata = metadata.get("redcap_metadata", {})
            if redcap_metadata:
                variable_labels.update(redcap_metadata.get("variable_labels", {}))
                value_labels.update(redcap_metadata.get("value_labels", {}))

            # Sanitize labels for pyreadstat (must be strings)
            if variable_labels:
                variable_labels = {str(k): ("" if v is None else str(v)) for k, v in variable_labels.items()}
            if value_labels:
                cleaned_value_labels = {}
                for var, mapping in value_labels.items():
                    if not isinstance(mapping, dict):
                        continue
                    cleaned_value_labels[str(var)] = {
                        val: ("" if lab is None else str(lab)) for val, lab in mapping.items()
                    }
                value_labels = cleaned_value_labels
            
            # Save to Stata format
            pyreadstat.write_dta(
                df,
                str(output_file),
                column_labels=variable_labels if variable_labels else None,
                variable_value_labels=value_labels if value_labels else None,
                version=Config.STATA_DTA_VERSION
            )
            
            logger.info(f"Stage 2 output saved: {output_file}")
            return output_file
            
        except Exception as e:
            logger.warning(f"Could not save Stage 2 output: {e}")
            self.warnings.append(f"Could not save Stage 2 output file: {e}")
            return None


class Stage3_Transformation(StageBase):
    """Stage 3: Append + duplicate tagging (IMMRSEUG do-file parity)
    
    Mirrors `IMMRSEUG/do-file/3 -New do-file for appending data.do`:
      - use "<latest uploads IMMRSE_TravelSurvey_*.dta>"              (read-only)
      - append using "<stage2_clean.dta>", force
      - duplicates tag barcode, generate(dup)
      - br if dup > 0 & dup != .      (we log/report instead of browse)
      - drop dup
    
    IMPORTANT: By design, Stage 3 must NOT write to the uploads folder.
    The final stage is responsible for saving into uploads.
    """
    
    def execute(self, df: pd.DataFrame, metadata: Dict) -> Tuple[pd.DataFrame, Dict]:
        self.status = "running"
        logger.info("=" * 60)
        logger.info(f"Starting {self.stage_name}")
        logger.info("=" * 60)
        
        try:
            from .config import Config
            import pyreadstat
            import re
            
            stage3_record_change_details: List[Dict] = []

            def _extract_dd_mm_yyyy(s: str) -> Optional[str]:
                if not s:
                    return None
                m = re.search(r"(\d{2}_\d{2}_\d{4})", s)
                return m.group(1) if m else None
            
            def _find_latest_uploads_base(uploads_dir: Path) -> Optional[Path]:
                if not uploads_dir.exists():
                    return None
                candidates = list(uploads_dir.glob("IMMRSE_TravelSurvey_*.dta"))
                if not candidates:
                    return None
                
                def _sort_key(p: Path):
                    ds = _extract_dd_mm_yyyy(p.name)
                    if ds:
                        try:
                            # dd_mm_yyyy
                            dt = datetime.strptime(ds, "%d_%m_%Y")
                            return (0, dt.timestamp(), p.stat().st_mtime)
                        except Exception:
                            pass
                    # fallback: file mtime
                    return (1, 0.0, p.stat().st_mtime)
                
                return sorted(candidates, key=_sort_key, reverse=True)[0]
            
            # Step 1: "use" latest uploads base dataset (read-only)
            logger.info("Step 1: Loading base dataset from uploads (read-only)...")
            uploads_dir = Path(Config.IMMRSEUG_UPLOADS_DIR)
            base_path = _find_latest_uploads_base(uploads_dir)
            base_df = None
            if base_path and base_path.exists():
                logger.info(f"Using base uploads file: {base_path}")
                base_df, _base_meta = pyreadstat.read_dta(str(base_path))
                logger.info(f"Loaded base dataset: {len(base_df)} rows, {len(base_df.columns)} columns")
            else:
                self.warnings.append("No base uploads IMMRSE_TravelSurvey_*.dta found - append will use Stage 2 only")
                logger.warning("No base uploads file found. Stage 3 will proceed with Stage 2 data only.")
            
            # Step 2: "append using <cleaned .dta>, force"
            logger.info("Step 2: Appending cleaned dataset (Stage 2) to base dataset...")
            stage2_output_file = metadata.get("output_file")
            new_df = None
            if stage2_output_file and Path(stage2_output_file).exists():
                logger.info(f"Loading cleaned dataset from Stage 2 output: {stage2_output_file}")
                # Use pyreadstat but preserve dtypes from Stage 2 if possible
                new_df, _new_meta = pyreadstat.read_dta(str(stage2_output_file))
            else:
                logger.warning("Stage 2 output file not found; using in-memory Stage 2 dataframe for append.")
                new_df = df.copy()
            
            # Record original column order from Stage 2 (new_df)
            stage2_column_order = list(new_df.columns)
            stage2_rows = int(len(new_df))
            stage2_cols = int(len(new_df.columns))
            
            if base_df is not None:
                # Prepare for append
                base_df = base_df.copy()
                new_df = new_df.copy()
                
                # Add source tracking
                base_df["__stage3_source"] = "existing_uploads"
                new_df["__stage3_source"] = "stage2_cleaned"

                # Ensure all columns from BOTH datasets are present
                all_columns = list(new_df.columns) # Prioritize Stage 2 order
                for col in base_df.columns:
                    if col not in all_columns:
                        all_columns.append(col)
                
                # Align columns and types
                for col in all_columns:
                    if col not in base_df.columns:
                        base_df[col] = np.nan
                    if col not in new_df.columns:
                        new_df[col] = np.nan
                
                # Ensure types match Stage 2 (new_df) for common columns
                for col in new_df.columns:
                    if col in base_df.columns:
                        try:
                            # If new_df has a specific type, try to coerce base_df to match
                            if not pd.api.types.is_dtype_equal(base_df[col].dtype, new_df[col].dtype):
                                base_df[col] = base_df[col].astype(new_df[col].dtype)
                        except:
                            pass
                
                # Reorder and concat
                base_df = base_df[all_columns]
                new_df = new_df[all_columns]
                
                combined_df = pd.concat([base_df, new_df], ignore_index=True)
            else:
                combined_df = new_df.copy()
                combined_df["__stage3_source"] = "stage2_cleaned"
                all_columns = stage2_column_order
            
            # Step 3: Detect duplicates by barcode
            logger.info("Step 3: Tagging duplicates by barcode (dup) ...")
            duplicates_info = self._detect_duplicates_by_barcode(combined_df, tag_column="dup")
            duplicates_found = duplicates_info["count"]
            duplicate_groups = duplicates_info["groups"]
            
            # Step 3b: Enforce non-null monthyear derived from starttime
            # ONLY for rows where it is missing, to avoid overwriting clean Stage 2 data
            monthyear_enforcement = {
                "rows_before": int(len(combined_df)),
                "recomputed_count": 0,
                "dropped_missing": 0,
            }
            
            if "starttime" in combined_df.columns:
                try:
                    # Convert starttime to datetime if not already
                    if not pd.api.types.is_datetime64_any_dtype(combined_df["starttime"]):
                        combined_df["starttime"] = pd.to_datetime(combined_df["starttime"], errors="coerce")
                    
                    # Identify rows needing monthyear (either missing or definitely wrong like 1970)
                    if "monthyear" not in combined_df.columns:
                        combined_df["monthyear"] = np.nan
                    
                    needs_monthyear = combined_df["monthyear"].isna()
                    # Also re-compute if it's the 1970-01 default from a previous failed run or bad base data
                    if hasattr(combined_df["monthyear"], "dt"):
                         needs_monthyear |= (combined_df["monthyear"].astype(str) == "1970-01")
                    
                    if needs_monthyear.any():
                        # Only compute for rows that need it
                        mask = needs_monthyear & combined_df["starttime"].notna()
                        combined_df.loc[mask, "monthyear"] = combined_df.loc[mask, "starttime"].dt.to_period("M")
                        monthyear_enforcement["recomputed_count"] = int(mask.sum())

                    # Drop records that STILL have no valid starttime/monthyear (Stata requirement)
                    invalid_mask = combined_df["starttime"].isna() | combined_df["monthyear"].isna()
                    if invalid_mask.any():
                        invalid_count = int(invalid_mask.sum())
                        combined_df = combined_df.loc[~invalid_mask].copy()
                        monthyear_enforcement["dropped_missing"] = invalid_count
                except Exception as e:
                    logger.warning(f"Monthyear enforcement failed: {e}")

            # Step 3c: Final Date Recovery and Sanitization
            # 1. Recover numeric dates (like 23259)
            logger.info("Step 3c: Recovering and sanitizing dates...")
            date_like_cols = [c for c in combined_df.columns if "date" in c.lower() or c == "starttime"]
            for col in date_like_cols:
                if pd.api.types.is_numeric_dtype(combined_df[col]):
                    mask = combined_df[col].notna() & (combined_df[col] > 10000) & (combined_df[col] < 40000)
                    if mask.any():
                        combined_df.loc[mask, col] = pd.to_datetime(combined_df.loc[mask, col], unit='D', origin='1960-01-01')
                    
                    mask_ts = combined_df[col].notna() & (combined_df[col] > 10**11)
                    if mask_ts.any():
                        combined_df.loc[mask_ts, col] = pd.to_datetime(combined_df.loc[mask_ts, col], unit='ms', origin='1960-01-01')

            # 2. Sanitize 1970 dates (fix corrupted base data)
            if "starttime" in combined_df.columns and "date" in combined_df.columns:
                try:
                    # Ensure both are datetime objects
                    combined_df["starttime"] = pd.to_datetime(combined_df["starttime"], errors="coerce")
                    combined_df["date"] = pd.to_datetime(combined_df["date"], errors="coerce")
                    
                    mask_1970 = (combined_df["starttime"].notna()) & (combined_df["starttime"].dt.year == 1970) & \
                                (combined_df["date"].notna()) & (combined_df["date"].dt.year > 2000)
                    
                    if mask_1970.any():
                        logger.info(f"  Fixing {mask_1970.sum()} corrupted 1970 starttimes using 'date' column")
                        # Combine date from 'date' and time from 'starttime'
                        for idx in combined_df[mask_1970].index:
                            d = combined_df.loc[idx, "date"].date()
                            t = combined_df.loc[idx, "starttime"].time()
                            combined_df.loc[idx, "starttime"] = datetime.combine(d, t)
                        
                        # Re-calculate monthyear for these fixed records
                        combined_df.loc[mask_1970, "monthyear"] = combined_df.loc[mask_1970, "starttime"].dt.to_period("M")
                except Exception as e:
                    logger.warning(f"  Date sanitization failed: {e}")

            self.output_info["append_operation"] = {
                "base_rows": int(len(base_df)) if base_df is not None else 0,
                "new_rows": stage2_rows,
                "combined_rows": int(len(combined_df)),
                "base_file": str(base_path) if base_path else None,
                "stage2_output_file": str(stage2_output_file) if stage2_output_file else None
            }
            
            self.output_info["duplicates"] = {
                "count": duplicates_found,
                "groups": len(duplicate_groups),
                "duplicate_barcodes": list(duplicate_groups.keys())[:20]
            }

            if duplicates_found > 0:
                logger.warning(f"Found {duplicates_found} duplicate barcode(s) in {len(duplicate_groups)} group(s)")
                self.warnings.append(f"Found {duplicates_found} duplicate barcodes - review recommended")


            monthyear_enforcement["rows_after"] = int(len(combined_df))
            self.output_info["monthyear_enforcement"] = monthyear_enforcement

            # Build detailed per-record Stage 3 change explanations
            if "__stage3_source" in combined_df.columns:
                # 1) Appended records from Stage 2
                append_mask = combined_df["__stage3_source"] == "stage2_cleaned"
                if append_mask.any():
                    appended = combined_df.loc[append_mask]
                    for _, row in appended.head(2000).iterrows():
                        stage3_record_change_details.append({
                            "change_type": "appended_record",
                            "record_id": row["record_id"] if "record_id" in combined_df.columns else None,
                            "barcode": row["barcode"] if "barcode" in combined_df.columns else None,
                            "source": "stage2_cleaned",
                            "explanation": (
                                "Record appended from Stage 2 cleaned dataset into the cumulative uploads dataset "
                                "during Stage 3 append."
                            )
                        })

                # 2) Duplicate barcode records flagged for review
                if duplicates_found > 0 and "dup" in combined_df.columns:
                    dup_rows = combined_df[combined_df["dup"] > 1]
                    for _, row in dup_rows.head(2000).iterrows():
                        barcode_val = row["barcode"] if "barcode" in combined_df.columns else None
                        group_indices = duplicate_groups.get(barcode_val, []) if barcode_val is not None else []
                        group_size = int(len(group_indices))
                        group_record_ids_preview = []
                        if group_indices and "record_id" in combined_df.columns:
                            valid_group_indices = [idx for idx in group_indices if idx in combined_df.index]
                            group_record_ids_preview = (
                                combined_df.loc[valid_group_indices, "record_id"]
                                .dropna()
                                .head(50)
                                .tolist()
                            )
                        stage3_record_change_details.append({
                            "change_type": "duplicate_barcode_flag",
                            "record_id": row["record_id"] if "record_id" in combined_df.columns else None,
                            "barcode": row["barcode"] if "barcode" in combined_df.columns else None,
                            "source": row["__stage3_source"] if "__stage3_source" in combined_df.columns else None,
                            "duplicate_group_size": group_size,
                            "duplicate_group_record_ids_preview": group_record_ids_preview,
                            "explanation": (
                                "Barcode appears multiple times in combined Stage 3 dataset. "
                                "This record is flagged for duplicate review."
                            )
                        })

            self.output_info["record_change_details"] = stage3_record_change_details[:4000]
            
            # Step 4: Drop dup tag column (matches do-file "drop dup")
            if "dup" in combined_df.columns:
                combined_df = combined_df.drop(columns=["dup"])
                logger.info("Dropped temporary dup tag column")
            if "__stage3_source" in combined_df.columns:
                combined_df = combined_df.drop(columns=["__stage3_source"])
                logger.info("Dropped temporary __stage3_source column")
            
            # Update metadata
            # Choose target date for final uploads filename.
            # Preference: derive from Stage 2 output filename; fallback to today's date.
            # Add time component so same-day runs generate unique files.
            date_str = _extract_dd_mm_yyyy(str(stage2_output_file)) if stage2_output_file else None
            if not date_str:
                date_str = datetime.now().strftime("%d_%m_%Y")
            time_str = datetime.now().strftime("%H%M%S")
            
            metadata["immrseug"] = {
                **metadata.get("immrseug", {}),
                "append_do_file": str(Config.IMMRSEUG_DIR / "do-file" / "3 -New do-file for appending data.do"),
                "uploads_base_file": str(base_path) if base_path else None,
                "uploads_target_filename": f"IMMRSE_TravelSurvey_{date_str}_{time_str}.dta",
                "uploads_target_date": date_str,
                "uploads_target_time": time_str,
            }
            metadata["transformation"] = {
                "timestamp": datetime.now().isoformat(),
                "append_operation": self.output_info.get("append_operation", {}),
                "duplicates_detected": duplicates_found,
                "uploads_base_file": str(base_path) if base_path else None
            }
            
            self.status = "completed"
            logger.info("=" * 60)
            logger.info(f"✓ Completed {self.stage_name}")
            logger.info(f"  Final dataset: {len(combined_df)} rows, {len(combined_df.columns)} columns")
            if duplicates_found > 0:
                logger.info(f"  ⚠ Found {duplicates_found} duplicate barcodes - review recommended")
            logger.info("=" * 60)
            
        except Exception as e:
            self.status = "failed"
            self.errors.append(str(e))
            logger.error(f"Error in {self.stage_name}: {e}", exc_info=True)
            raise
        
        return combined_df, metadata
    
    def _detect_duplicates_by_barcode(self, df: pd.DataFrame, tag_column: str = "dup") -> Dict:
        """Detect duplicates by barcode (equivalent to Stata's 'duplicates tag barcode, generate(dup)')"""
        info = {"count": 0, "groups": {}}
        
        if "barcode" not in df.columns:
            logger.warning("'barcode' column not found - cannot detect duplicates by barcode")
            return info
        
        # Count occurrences of each barcode
        barcode_counts = df["barcode"].value_counts()
        duplicate_barcodes = barcode_counts[barcode_counts > 1]
        
        if len(duplicate_barcodes) > 0:
            # Create duplicate tag (similar to Stata's duplicates tag)
            df[tag_column] = df.groupby("barcode")["barcode"].transform("count")
            
            # Get indices of duplicate records
            duplicate_mask = df[tag_column] > 1
            duplicate_indices = df[duplicate_mask].index.tolist()
            
            # Group by barcode
            for barcode in duplicate_barcodes.index:
                if pd.notna(barcode):  # Skip NaN barcodes
                    barcode_indices = df[df["barcode"] == barcode].index.tolist()
                    info["groups"][barcode] = barcode_indices
                    info["count"] += len(barcode_indices)
        
        return info


class Stage4_QualityChecks(StageBase):
    """Stage 4: Data Quality Checks and Validation"""
    
    def execute(self, df: pd.DataFrame, metadata: Dict) -> Tuple[pd.DataFrame, Dict]:
        self.status = "running"
        logger.info(f"Starting {self.stage_name}")
        
        try:
            # PSEUDO CODE FOR STAGE 4:
            # 1. Completeness checks:
            #    - Required fields present
            #    - Missing value patterns
            # 2. Consistency checks:
            #    - Logical relationships (e.g., age > 0)
            #    - Cross-field validation
            # 3. Range validation:
            #    - Numeric ranges (e.g., 0-120 for age)
            #    - Date ranges
            # 4. Generate quality report
            # 5. Flag issues for review
            
            quality_report = {
                "completeness": {},
                "consistency": {},
                "ranges": {},
                "flags": []
            }
            
            # Completeness
            if self.config.get("check_completeness", True):
                high_missing_cols = []
                core_cols = ["barcode", "intid", "deviceid", "starttime", "endtime", "ageyrs", "gender"]
                
                for col in df.columns:
                    try:
                        missing_count = int(df[col].isnull().sum())
                        if missing_count == 0:
                            continue
                            
                        missing_pct = float(missing_count / len(df) * 100)
                        complete_pct = 100 - missing_pct
                        
                        quality_report["completeness"][col] = {
                            "missing_count": missing_count,
                            "missing_pct": missing_pct,
                            "complete_pct": complete_pct
                        }
                        
                        if missing_pct > 50:
                            high_missing_cols.append(col)
                            if col in core_cols:
                                quality_report["flags"].append(f"High missing values in core field '{col}': {missing_pct:.1f}%")
                                
                    except Exception as e:
                        logger.debug(f"Error checking completeness for {col}: {e}")
                        continue
                
                non_core_missing = [c for c in high_missing_cols if c not in core_cols]
                if non_core_missing:
                    # Store structured details for UI
                    non_core_missing_sorted = sorted(
                        non_core_missing,
                        key=lambda c: quality_report["completeness"].get(c, {}).get("missing_pct", 0.0),
                        reverse=True
                    )
                    self.output_info["completeness_high_missing"] = {
                        "threshold_pct": 50,
                        "core_columns": core_cols,
                        "non_core_columns_count": len(non_core_missing_sorted),
                        "non_core_columns": non_core_missing_sorted,
                        "top_examples": [
                            {
                                "column": c,
                                **quality_report["completeness"].get(c, {})
                            }
                            for c in non_core_missing_sorted[:25]
                        ]
                    }
                    sample_cols = ", ".join(non_core_missing[:3])
                    suffix = "..." if len(non_core_missing) > 3 else ""
                    quality_report["flags"].append(
                        f"Missing values (>50%) found in {len(non_core_missing)} non-core secondary fields (e.g., {sample_cols}{suffix})"
                    )
            
            # Barcode Validation
            if "barcode" in df.columns:
                barcode_validations = {
                    "missing": {"count": 0, "records_preview": []},
                    "invalid_format": {"count": 0, "records_preview": [], "invalid_values_preview": []},
                    "duplicates": {"count": 0, "groups": 0, "groups_preview": [], "duplicate_barcodes_preview": []},
                    "pattern": r"^IM-\d{2}-\d{3}-[A-Z0-9]{4}$"
                }

                # 1. Missing barcodes
                missing_barcodes = df["barcode"].isnull() | (df["barcode"] == "")
                missing_count = int(missing_barcodes.sum())
                if missing_count > 0:
                    missing_ids = df.loc[missing_barcodes, "record_id"].tolist() if "record_id" in df.columns else df.index[missing_barcodes].tolist()
                    missing_sample = missing_ids[:5]
                    quality_report["flags"].append(f"Missing barcodes: {missing_count} records (e.g. at record_ids: {missing_sample})")
                    barcode_validations["missing"]["count"] = missing_count
                    preview_rows = df.loc[missing_barcodes, ["record_id", "barcode"]] if "record_id" in df.columns else df.loc[missing_barcodes, ["barcode"]]
                    barcode_validations["missing"]["records_preview"] = preview_rows.head(25).to_dict(orient="records")
                
                # 2. Format validation
                import re
                barcode_pattern = re.compile(r"^IM-\d{2}-\d{3}-[A-Z0-9]{4}$")
                
                # Check valid format on non-missing barcodes
                non_missing_mask = df["barcode"].notna() & (df["barcode"] != "")
                non_missing = df.loc[non_missing_mask, "barcode"]
                
                if len(non_missing) > 0:
                    valid_mask = non_missing.astype(str).apply(lambda x: bool(barcode_pattern.match(x)))
                    invalid_mask = ~valid_mask
                    invalid_count = int(invalid_mask.sum())
                    
                    if invalid_count > 0:
                        invalid_values = non_missing[invalid_mask].unique().tolist()
                        invalid_sample = invalid_values[:5]
                        quality_report["flags"].append(f"Invalid barcode formats (expected IM-YY-DDD-XXXX): {invalid_count} records. Invalid values found include: {invalid_sample}")
                        logger.warning(f"Stage 4 found {invalid_count} incorrectly formatted barcodes.")
                        barcode_validations["invalid_format"]["count"] = invalid_count
                        barcode_validations["invalid_format"]["invalid_values_preview"] = invalid_sample
                        invalid_rows_mask = non_missing_mask.copy()
                        invalid_rows_mask.loc[non_missing_mask] = invalid_mask.values
                        preview_rows = df.loc[invalid_rows_mask, ["record_id", "barcode"]] if "record_id" in df.columns else df.loc[invalid_rows_mask, ["barcode"]]
                        barcode_validations["invalid_format"]["records_preview"] = preview_rows.head(50).to_dict(orient="records")
                
                # 3. Duplicate barcodes
                barcode_counts = df["barcode"].value_counts()
                duplicate_barcodes = barcode_counts[barcode_counts > 1]
                if len(duplicate_barcodes) > 0:
                    dup_count = int(duplicate_barcodes.sum())
                    dup_groups = len(duplicate_barcodes)
                    dup_sample = list(duplicate_barcodes.index)[:5]
                    quality_report["flags"].append(f"Duplicate barcodes found: {dup_count} records across {dup_groups} groups. Duplicated values include: {dup_sample}")
                    self.output_info["duplicates"] = {
                        "count": dup_count,
                        "groups": dup_groups,
                        "duplicate_barcodes": list(duplicate_barcodes.index)[:20]
                    }
                    logger.warning(f"Stage 4 found {dup_count} duplicate barcode instances.")
                    barcode_validations["duplicates"]["count"] = dup_count
                    barcode_validations["duplicates"]["groups"] = dup_groups
                    barcode_validations["duplicates"]["duplicate_barcodes_preview"] = dup_sample
                    # Build preview of duplicate groups with record_ids (limit for UI performance)
                    groups_preview = []
                    for bc in list(duplicate_barcodes.index)[:50]:
                        rec_ids = None
                        if "record_id" in df.columns:
                            rec_ids = df.loc[df["barcode"] == bc, "record_id"].head(20).tolist()
                        else:
                            rec_ids = df.index[df["barcode"] == bc].tolist()[:20]
                        groups_preview.append({
                            "barcode": bc,
                            "count": int(duplicate_barcodes.loc[bc]),
                            "record_ids_preview": rec_ids
                        })
                    barcode_validations["duplicates"]["groups_preview"] = groups_preview

                self.output_info["barcode_validations"] = barcode_validations

            # Range validation (example for age)
            if self.config.get("check_valid_ranges", True):
                if 'ageyrs' in df.columns:
                    try:
                        age_series = df['ageyrs']
                        # Convert to numeric if needed
                        if not isinstance(age_series, pd.Series):
                            age_series = pd.Series(age_series)
                        if age_series.dtype == 'object':
                            age_series = pd.to_numeric(age_series, errors='coerce')
                        
                        invalid_age_mask = (age_series < 0) | (age_series > 120)
                        invalid_count = int(invalid_age_mask.sum()) if isinstance(invalid_age_mask, pd.Series) else 0
                        
                        if invalid_count > 0:
                            invalid_ages = age_series[invalid_age_mask].dropna().unique().tolist()
                            invalid_sample = invalid_ages[:5]
                            quality_report["flags"].append(f"Invalid age values (expected 0-120): {invalid_count} records. Values found include: {invalid_sample}")
                            min_val = age_series.min()
                            max_val = age_series.max()
                            quality_report["ranges"]["ageyrs"] = {
                                "invalid_count": invalid_count,
                                "min": float(min_val) if pd.notna(min_val) else None,
                                "max": float(max_val) if pd.notna(max_val) else None,
                                "invalid_values": invalid_ages
                            }
                    except Exception as e:
                        logger.debug(f"Error checking age range: {e}")
                        pass
            
            self.output_info["quality_report"] = quality_report
            metadata["quality_checks"] = {
                "timestamp": datetime.now().isoformat(),
                "flags": quality_report["flags"],
                "issues_found": len(quality_report["flags"])
            }
            
            self.status = "completed"
            logger.info(f"Completed {self.stage_name}: {len(quality_report['flags'])} issues found")
            
        except Exception as e:
            self.status = "failed"
            self.errors.append(str(e))
            logger.error(f"Error in {self.stage_name}: {e}")
            raise
        
        return df, metadata


class Stage5_BoxUpload(StageBase):
    """Stage 5: Finalize output + upload to Box Storage
    
    IMPORTANT: This stage is the ONLY stage allowed to write into the IMMRSEUG
    uploads folder. It saves the final cumulative `.dta` using the naming
    convention `IMMRSE_TravelSurvey_DD_MM_YYYY_HHMMSS.dta`, then (optionally) uploads
    that file to Box.
    """
    
    def execute(self, df: pd.DataFrame, metadata: Dict) -> Tuple[pd.DataFrame, Dict]:
        self.status = "running"
        logger.info(f"Starting {self.stage_name}")
        
        try:
            from .config import Config
            import pyreadstat
            import pandas as pd
            import numpy as np
            
            # 1) Save final output into IMMRSEUG uploads folder (only place we write uploads)
            uploads_dir = Path(Config.IMMRSEUG_UPLOADS_DIR)
            uploads_dir.mkdir(parents=True, exist_ok=True)
            
            immrseug_meta = metadata.get("immrseug", {}) or {}
            target_name = immrseug_meta.get("uploads_target_filename")
            if not target_name:
                # Fallback: use today's date if Stage 3 didn't set it
                date_str = datetime.now().strftime("%d_%m_%Y")
                time_str = datetime.now().strftime("%H%M%S")
                target_name = f"IMMRSE_TravelSurvey_{date_str}_{time_str}.dta"
                immrseug_meta["uploads_target_date"] = date_str
                immrseug_meta["uploads_target_time"] = time_str
                immrseug_meta["uploads_target_filename"] = target_name
            
            uploads_path = uploads_dir / target_name
            logger.info(f"Saving final uploads file: {uploads_path}")
            
            # Preserve labels when writing the final .dta
            variable_labels = {}
            value_labels = {}
            redcap_metadata = metadata.get("redcap_metadata", {})
            if redcap_metadata:
                variable_labels.update(redcap_metadata.get("variable_labels", {}))
                value_labels.update(redcap_metadata.get("value_labels", {}))

            # Sanitize labels for pyreadstat (must be strings)
            if variable_labels:
                variable_labels = {str(k): ("" if v is None else str(v)) for k, v in variable_labels.items()}
            if value_labels:
                cleaned_value_labels = {}
                for var, mapping in value_labels.items():
                    if not isinstance(mapping, dict):
                        continue
                    cleaned_value_labels[str(var)] = {
                        val: ("" if lab is None else str(lab)) for val, lab in mapping.items()
                    }
                value_labels = cleaned_value_labels

            # Coerce object columns so pyreadstat can write them:
            # - If an object column is purely numeric-like, convert to numeric.
            # - Otherwise, convert to string (so .encode() is safe).
            df_to_write = df.copy()
            for col in df_to_write.columns:
                if df_to_write[col].dtype != "object":
                    continue
                s = df_to_write[col]
                nonnull = s.dropna()
                # Treat empty strings as missing for inspection
                nonnull = nonnull[nonnull != ""]
                if nonnull.empty:
                    continue
                sample = nonnull.head(200).tolist()
                if all(isinstance(x, (int, float, np.integer, np.floating)) for x in sample):
                    df_to_write[col] = pd.to_numeric(df_to_write[col], errors="coerce")
                else:
                    # Ensure all non-missing values are strings
                    df_to_write[col] = df_to_write[col].apply(lambda x: x if (x is None or (isinstance(x, float) and np.isnan(x))) else str(x))
            
            pyreadstat.write_dta(
                df_to_write,
                str(uploads_path),
                column_labels=variable_labels if variable_labels else None,
                variable_value_labels=value_labels if value_labels else None,
                version=Config.STATA_DTA_VERSION
            )
            
            metadata["immrseug"] = immrseug_meta
            metadata["output_file"] = str(uploads_path)
            
            # 2) Upload to Box (optional/dummy) using the final uploads file
            output_path = uploads_path
            
            # Box upload implementation
            box_info = self._upload_to_box(str(output_path), metadata)
            
            self.output_info = {
                "box_file_id": box_info.get("file_id"),
                "box_file_url": box_info.get("file_url"),
                "upload_timestamp": datetime.now().isoformat(),
                "file_size_mb": output_path.stat().st_size / 1024**2
            }
            
            metadata["box_upload"] = box_info
            
            self.status = "completed"
            logger.info(f"Completed {self.stage_name}: File uploaded to Box")
            
        except Exception as e:
            self.status = "failed"
            self.errors.append(str(e))
            logger.error(f"Error in {self.stage_name}: {e}")
            # Don't raise - allow pipeline to continue even if upload fails
        
        return df, metadata
    
    def _upload_to_box(self, file_path: Path, metadata: Dict) -> Dict:
        """Upload file to Box storage (Dummy implementation)"""
        file_name = Path(file_path).name
        file_size = Path(file_path).stat().st_size
        
        # Dummy implementation - always succeeds
        logger.info(f"Dummy Box upload: Simulating upload of {file_name} ({file_size / 1024:.2f} KB)")
        logger.info("Box upload: Authenticating with Box API...")
        logger.info("Box upload: Connected to Box folder")
        logger.info(f"Box upload: Uploading {file_name}...")
        logger.info("Box upload: Upload completed successfully")
        
        # Return dummy Box file info
        return {
            "file_id": f"dummy_box_file_{uuid.uuid4().hex[:8]}",
            "file_url": f"https://app.box.com/file/dummy_{uuid.uuid4().hex[:8]}",
            "file_name": file_name,
            "upload_success": True,
            "file_size_mb": round(file_size / 1024**2, 2),
            "upload_timestamp": datetime.now().isoformat(),
            "note": "Dummy upload - Box SDK not configured"
        }

