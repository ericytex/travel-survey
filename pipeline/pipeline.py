"""
Main pipeline orchestrator
"""
import pandas as pd
import numpy as np
from pathlib import Path
from typing import Dict, Optional, Tuple
import logging
import uuid
from datetime import datetime
import pyreadstat

from .config import Config
from .versioning import VersionManager
from .persistence import PipelineStateManager
from .stages import (
    Stage1_Ingestion, Stage2_Cleaning, Stage3_Transformation,
    Stage4_QualityChecks, Stage5_BoxUpload
)
from .redcap_parser import find_redcap_do_file, load_redcap_nohdrs_csv

logger = logging.getLogger(__name__)

class Pipeline:
    """Main pipeline orchestrator"""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config()
        self.version_manager = VersionManager(self.config.METADATA_DIR)
        self.state_manager = PipelineStateManager(self.config.STATE_DIR)
        self.stages = []
        self.current_run_id = None
        self.current_version = None
        self.metadata = {}
        self.current_df = None  # Store current dataframe state
        self.original_df = None  # Store original input dataframe (before any processing)
        # Stage snapshots for Data Viewer comparisons (0 = original input)
        self.stage_dataframes = {}  # Dict[int, pd.DataFrame]
        self.original_labels = None  # Store original labels before Stage 1 processing
        self.initialized = False
        self.redcap_metadata = None  # Store REDCap metadata if NOHDRS CSV is loaded
        
    def initialize(self, input_file: Path) -> str:
        """Initialize pipeline with input file"""
        self.current_run_id = str(uuid.uuid4())
        self.current_version = self.version_manager.create_version(
            input_file, self.current_run_id
        )
        self.metadata = {
            "run_id": self.current_run_id,
            "version_id": self.current_version["version_id"],
            "input_file": str(input_file),
            "start_time": datetime.now().isoformat(),
            "stages": {}
        }
        return self.current_version["version_id"]
    
    def load_data(self, input_file: Path, do_file: Optional[Path] = None) -> pd.DataFrame:
        """Load data from CSV or Stata file
        
        Automatically detects and handles REDCap NOHDRS CSV files by:
        1. Finding the corresponding STATA .do file (or using provided do_file)
        2. Parsing variable names and labels from the .do file
        3. Loading the CSV with proper column names
        
        Args:
            input_file: Path to the input CSV or Stata file
            do_file: Optional path to the STATA .do file (for REDCap NOHDRS CSV)
        """
        input_file = Path(input_file)
        
        if not input_file.exists():
            raise FileNotFoundError(f"Input file not found: {input_file}")
        
        logger.info(f"Loading data from {input_file}")
        
        if input_file.suffix.lower() == '.csv':
            # Check if this is a REDCap NOHDRS CSV file
            if "NOHDRS" in input_file.name.upper():
                logger.info("Detected REDCap NOHDRS CSV - loading with .do file metadata")
                # Use provided do_file or try to find it
                if do_file:
                    do_file_path = Path(do_file)
                    if not do_file_path.exists():
                        raise FileNotFoundError(f"Provided .do file not found: {do_file_path}")
                    logger.info(f"Using provided .do file: {do_file_path}")
                else:
                    do_file_path = find_redcap_do_file(input_file)
                    if not do_file_path:
                        raise FileNotFoundError(
                            f"Could not find corresponding STATA .do file for {input_file}. "
                            "Please provide the .do file or ensure it's in the same directory."
                        )
                
                df, redcap_metadata = load_redcap_nohdrs_csv(input_file, do_file_path)
                # Store REDCap metadata in instance for later use
                self.redcap_metadata = redcap_metadata
            else:
                # Standard CSV with headers
                df = pd.read_csv(input_file, low_memory=False)
        elif input_file.suffix.lower() == '.dta':
            df, meta = pyreadstat.read_dta(str(input_file))
            # Store original labels if they exist
            if meta:
                original_var_labels = {}
                original_val_labels = {}
                
                # Extract variable labels (column labels)
                if hasattr(meta, 'column_labels') and meta.column_labels:
                    original_var_labels = meta.column_labels
                    logger.info(f"Found {len(meta.column_labels)} original variable labels in Stata file")
                
                # Extract value labels if available
                # Note: pyreadstat may store value labels differently
                # Check common attributes
                if hasattr(meta, 'value_labels') and meta.value_labels:
                    original_val_labels = meta.value_labels
                    logger.info(f"Found value labels for {len(meta.value_labels)} variables")
                elif hasattr(meta, 'variable_value_labels') and meta.variable_value_labels:
                    original_val_labels = meta.variable_value_labels
                    logger.info(f"Found value labels for {len(meta.variable_value_labels)} variables")
                
                if original_var_labels or original_val_labels:
                    self.original_labels = {
                        "variable_labels": original_var_labels,
                        "value_labels": original_val_labels
                    }
        else:
            raise ValueError(f"Unsupported file format: {input_file.suffix}")
        
        logger.info(f"Loaded {len(df)} rows and {len(df.columns)} columns")
        return df
    
    def load_metadata(self, input_file: Path, do_file: Optional[Path] = None) -> Dict:
        """Load metadata from .do file and/or Data Dictionary"""
        from .redcap_parser import (
            REDCapDoFileParser, 
            REDCapDictionaryParser,
            find_redcap_do_file, 
            find_redcap_dictionary_file
        )
        
        metadata = {
            "source_file": str(input_file),
            "load_time": datetime.now().isoformat(),
            "redcap_metadata": {
                "variable_labels": {},
                "value_labels": {},
                "field_types": {},
                "date_formats": {}
            }
        }
        
        # 1. Try to find and parse Data Dictionary (Highest priority)
        dict_file = find_redcap_dictionary_file(input_file)
        if dict_file:
            try:
                dict_parser = REDCapDictionaryParser(dict_file)
                dict_meta = dict_parser.parse()
                metadata["redcap_metadata"].update(dict_meta)
                metadata["redcap_metadata"]["dictionary_file"] = str(dict_file)
                logger.info(f"Enriched metadata with {len(dict_meta['value_labels'])} value labels from Data Dictionary")
            except Exception as e:
                logger.warning(f"Error parsing Data Dictionary: {e}")
        
        # 2. Try to find and parse .do file (Enrich/Merge)
        if not do_file:
            do_file = find_redcap_do_file(input_file)
            
        if do_file:
            try:
                do_parser = REDCapDoFileParser(do_file)
                do_meta = do_parser.parse()
                
                # Merge: Only add if not already present from dictionary
                for key in ["variable_labels", "value_labels", "date_formats"]:
                    if key in do_meta:
                        for var, val in do_meta[key].items():
                            if var not in metadata["redcap_metadata"][key]:
                                metadata["redcap_metadata"][key][var] = val
                
                metadata["redcap_metadata"]["do_file"] = str(do_file)
                logger.info(f"Merged metadata from .do file: {do_file}")
            except Exception as e:
                logger.warning(f"Error parsing .do file: {e}")
        
        return metadata
    
    def run(self, input_file: Path, output_file: Optional[Path] = None, do_file: Optional[Path] = None) -> Dict:
        """Run the complete pipeline
        
        Args:
            input_file: Path to input CSV or Stata file
            output_file: Optional path for output file
            do_file: Optional path to STATA .do file (for REDCap NOHDRS CSV)
        """
        try:
            # Initialize
            version_id = self.initialize(input_file)
            
            # Load data and metadata
            df = self.load_data(input_file, do_file)
            self.metadata = self.load_metadata(input_file, do_file)
            
            self.original_df = df.copy()
            self.current_df = df
            self.stage_dataframes = {0: self.original_df}
            
            # Store REDCap metadata if available
            if self.redcap_metadata:
                self.metadata["redcap_metadata"] = {
                    "value_labels": self.redcap_metadata["value_labels"],
                    "variable_labels": self.redcap_metadata["variable_labels"],
                    "date_formats": self.redcap_metadata["date_formats"]
                }
            
            # Initialize stages (Stage 5 will run after file is saved)
            stage1 = Stage1_Ingestion("Stage 1: Ingestion", self.config.CLEANING)
            stage2 = Stage2_Cleaning("Stage 2: Cleaning", self.config.CLEANING)
            stage3 = Stage3_Transformation("Stage 3: Transformation", self.config.TRANSFORMATION)
            stage4 = Stage4_QualityChecks("Stage 4: Quality Checks", self.config.QUALITY_CHECKS)
            stage5 = Stage5_BoxUpload("Stage 5: Box Upload", {"box_config": self.config.BOX_CONFIG})
            
            # Run stages 1-4 first
            for stage in [stage1, stage2, stage3, stage4]:
                logger.info(f"Running {stage.stage_name}")
                df, self.metadata = stage.execute(df, self.metadata)
                self.current_df = df
                # snapshot after each stage number 1..4
                stage_num = int(stage.stage_name.split(":")[0].replace("Stage", "").strip()) if stage.stage_name.startswith("Stage") else None
                if stage_num:
                    self.stage_dataframes[stage_num] = df.copy()
                self.metadata["stages"][stage.stage_name] = stage.get_status()
                
                # Update version manager (clean metadata first)
                stage_status = self._clean_metadata_for_json(stage.get_status())
                self.version_manager.update_version(version_id, {
                    "stages": {stage.stage_name: stage_status}
                })
                
                # Save pipeline state after each stage
                self._save_pipeline_state()
                
                if stage.status == "failed":
                    logger.error(f"Pipeline failed at {stage.stage_name}")
                    break
            
            # Check for duplicate column names before saving
            if df.columns.duplicated().any():
                duplicates = df.columns[df.columns.duplicated()].tolist()
                logger.warning(f"Duplicate column names detected: {duplicates}")
                # Fix duplicates by appending numeric suffix
                cols = list(df.columns)
                seen = {}
                new_cols = []
                for i, col in enumerate(cols):
                    if col in seen:
                        counter = seen[col]
                        new_col = f'{col}_{counter}'
                        while new_col in new_cols:
                            counter += 1
                            new_col = f'{col}_{counter}'
                        new_cols.append(new_col)
                        seen[col] = counter + 1
                    else:
                        new_cols.append(col)
                        seen[col] = 1
                df.columns = new_cols
                logger.info(f"Fixed duplicate columns: {duplicates}")
            
            # Stage 5 is responsible for final persistence (including uploads folder write)
            logger.info(f"Running {stage5.stage_name}")
            df, self.metadata = stage5.execute(df, self.metadata)
            self.current_df = df
            self.stage_dataframes[5] = df.copy()
            self.metadata["stages"][stage5.stage_name] = stage5.get_status()
            
            # Update version manager for Stage 5
            stage5_status = self._clean_metadata_for_json(stage5.get_status())
            self.version_manager.update_version(version_id, {
                "stages": {stage5.stage_name: stage5_status}
            })
            
            self.stages = [stage1, stage2, stage3, stage4, stage5]
            
            # Save final state
            self._save_pipeline_state()
            
            # Update final status
            all_completed = all(s.status == "completed" for s in self.stages)
            final_status = "completed" if all_completed else "failed"
            
            # Clean metadata before saving
            cleaned_metadata = self._clean_metadata_for_json(self.metadata)
            
            self.version_manager.update_version(version_id, {
                "status": final_status,
                "output_file": self.metadata.get("output_file"),
                "end_time": datetime.now().isoformat(),
                "metadata": cleaned_metadata
            })
            
            self.metadata["status"] = final_status
            self.metadata["end_time"] = datetime.now().isoformat()
            
            logger.info(f"Pipeline completed with status: {final_status}")
            
            return {
                "version_id": version_id,
                "status": final_status,
                "output_file": self.metadata.get("output_file"),
                "stages": {s.stage_name: s.get_status() for s in self.stages},
                "metadata": self.metadata
            }
            
        except Exception as e:
            logger.error(f"Pipeline error: {e}", exc_info=True)
            if self.current_version:
                self.version_manager.update_version(
                    self.current_version["version_id"],
                    {"status": "failed", "error": str(e)}
                )
            raise
    
    def initialize_pipeline(self, input_file: Path, do_file: Optional[Path] = None) -> Dict:
        """Initialize pipeline with input file (without running stages)
        
        Args:
            input_file: Path to input CSV or Stata file
            do_file: Optional path to STATA .do file (for REDCap NOHDRS CSV)
        """
        try:
            version_id = self.initialize(input_file)
            df = self.load_data(input_file, do_file)
            self.original_df = df.copy()  # Store original input data for comparison
            self.current_df = df
            self.stage_dataframes = {0: self.original_df}
            self.initialized = True
            
            # Initialize stages (but don't run them)
            stage1 = Stage1_Ingestion("Stage 1: Ingestion", self.config.CLEANING)
            stage2 = Stage2_Cleaning("Stage 2: Cleaning", self.config.CLEANING)
            stage3 = Stage3_Transformation("Stage 3: Transformation", self.config.TRANSFORMATION)
            stage4 = Stage4_QualityChecks("Stage 4: Quality Checks", self.config.QUALITY_CHECKS)
            stage5 = Stage5_BoxUpload("Stage 5: Box Upload", {"box_config": self.config.BOX_CONFIG})
            
            self.stages = [stage1, stage2, stage3, stage4, stage5]
            
            # Save initial state
            self._save_pipeline_state()
            
            return {
                "version_id": version_id,
                "status": "initialized",
                "rows": len(df),
                "columns": len(df.columns),
                "stages": [s.stage_name for s in self.stages]
            }
        except Exception as e:
            logger.error(f"Pipeline initialization error: {e}", exc_info=True)
            raise
    
    def run_stage(self, stage_number: int, output_file: Optional[Path] = None) -> Dict:
        """Run a single stage"""
        if not self.initialized:
            raise ValueError("Pipeline not initialized. Call initialize_pipeline first.")
        
        if stage_number < 1 or stage_number > len(self.stages):
            raise ValueError(f"Invalid stage number. Must be between 1 and {len(self.stages)}")
        
        stage = self.stages[stage_number - 1]
        version_id = self.metadata.get("version_id")
        
        try:
            logger.info("=" * 60)
            logger.info(f"RUNNING STAGE {stage_number}: {stage.stage_name.upper()}")
            logger.info("=" * 60)
            logger.info(f"Running {stage.stage_name}")
            self.current_df, self.metadata = stage.execute(self.current_df, self.metadata)
            # Snapshot output for Data Viewer comparisons
            if self.current_df is not None:
                self.stage_dataframes[stage_number] = self.current_df.copy()
            self.metadata["stages"][stage.stage_name] = stage.get_status()
            
            # Update version manager
            stage_status = self._clean_metadata_for_json(stage.get_status())
            self.version_manager.update_version(version_id, {
                "stages": {stage.stage_name: stage_status}
            })
            
            # Save pipeline state after stage execution
            self._save_pipeline_state()
            
            # Log stage completion
            logger.info("=" * 60)
            logger.info(f"STAGE {stage_number} COMPLETED: {stage.stage_name}")
            logger.info(f"Status: {stage.status}")
            if stage_number == 1:
                logger.info(f"Pipeline will now stop after Stage 1 as requested.")
            logger.info("=" * 60)
            
            # If this is stage 4 (last data stage), save output
            if stage_number == 4 and output_file:
                # Check for duplicate column names before saving
                if self.current_df.columns.duplicated().any():
                    duplicates = self.current_df.columns[self.current_df.columns.duplicated()].tolist()
                    logger.warning(f"Duplicate column names detected: {duplicates}")
                    cols = list(self.current_df.columns)
                    seen = {}
                    new_cols = []
                    for col in cols:
                        if col in seen:
                            counter = seen[col]
                            new_col = f'{col}_{counter}'
                            while new_col in new_cols:
                                counter += 1
                                new_col = f'{col}_{counter}'
                            new_cols.append(new_col)
                            seen[col] = counter + 1
                        else:
                            new_cols.append(col)
                            seen[col] = 1
                    self.current_df.columns = new_cols
                    logger.info(f"Fixed duplicate columns: {duplicates}")
                
                self._save_output(self.current_df, output_file)
                self.metadata["output_file"] = str(output_file)
            
            # If this is stage 5, it needs output_file in metadata
            if stage_number == 5:
                if not self.metadata.get("output_file"):
                    if output_file is None:
                        output_file = self._generate_output_filename(version_id)
                    self.metadata["output_file"] = str(output_file)
            
            return {
                "stage": stage.stage_name,
                "status": stage.status,
                "stage_number": stage_number,
                "rows": len(self.current_df),
                "columns": len(self.current_df.columns),
                "stage_status": stage.get_status()
            }
            
        except Exception as e:
            logger.error(f"Error running {stage.stage_name}: {e}", exc_info=True)
            raise
    
    def run_stages_from(self, start_stage: int, output_file: Optional[Path] = None) -> Dict:
        """Run stages from a starting stage to the end"""
        if not self.initialized:
            raise ValueError("Pipeline not initialized. Call initialize_pipeline first.")
        
        results = []
        version_id = self.metadata.get("version_id")
        
        try:
            # Run stages from start_stage to end
            for i in range(start_stage - 1, len(self.stages)):
                stage = self.stages[i]
                stage_num = i + 1
                
                logger.info(f"Running {stage.stage_name}")
                self.current_df, self.metadata = stage.execute(self.current_df, self.metadata)
                # Snapshot output for Data Viewer comparisons
                if self.current_df is not None:
                    self.stage_dataframes[stage_num] = self.current_df.copy()
                self.metadata["stages"][stage.stage_name] = stage.get_status()
                
                # Update version manager
                stage_status = self._clean_metadata_for_json(stage.get_status())
                self.version_manager.update_version(version_id, {
                    "stages": {stage.stage_name: stage_status}
                })
                
                # Save pipeline state after each stage
                self._save_pipeline_state()
                
                results.append({
                    "stage": stage.stage_name,
                    "status": stage.status,
                    "stage_number": stage_num
                })
                
                if stage.status == "failed":
                    logger.error(f"Pipeline failed at {stage.stage_name}")
                    break
                
                # Save after stage 4
                if stage_num == 4:
                    if output_file is None:
                        output_file = self._generate_output_filename(version_id)
                    
                    # Check for duplicate column names before saving
                    if self.current_df.columns.duplicated().any():
                        duplicates = self.current_df.columns[self.current_df.columns.duplicated()].tolist()
                        logger.warning(f"Duplicate column names detected: {duplicates}")
                        cols = list(self.current_df.columns)
                        seen = {}
                        new_cols = []
                        for col in cols:
                            if col in seen:
                                counter = seen[col]
                                new_col = f'{col}_{counter}'
                                while new_col in new_cols:
                                    counter += 1
                                    new_col = f'{col}_{counter}'
                                new_cols.append(new_col)
                                seen[col] = counter + 1
                            else:
                                new_cols.append(col)
                                seen[col] = 1
                        self.current_df.columns = new_cols
                        logger.info(f"Fixed duplicate columns: {duplicates}")
                    
                    self._save_output(self.current_df, output_file)
                    self.metadata["output_file"] = str(output_file)
            
            # Update final status
            all_completed = all(s.status == "completed" for s in self.stages)
            final_status = "completed" if all_completed else "failed"
            
            return {
                "status": final_status,
                "stages_run": results,
                "output_file": str(output_file) if output_file else self.metadata.get("output_file")
            }
            
        except Exception as e:
            logger.error(f"Error running stages: {e}", exc_info=True)
            raise
    
    def _generate_output_filename(self, version_id: str) -> Path:
        """Generate output filename with version"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"TravelSurveyImmrse_{version_id}.dta"
        return self.config.OUTPUT_DIR / filename
    
    def _save_output(self, df: pd.DataFrame, output_file: Path):
        """Save DataFrame to Stata format"""
        output_file = Path(output_file)
        logger.info(f"Saving output to {output_file}")
        
        try:
            import pyreadstat
            
            # Prepare variable labels (if available in metadata)
            variable_labels = {}
            if "field_labels" in self.metadata:
                variable_labels = self.metadata["field_labels"]
            
            # Save to Stata
            pyreadstat.write_dta(
                df,
                str(output_file),
                column_labels=variable_labels if variable_labels else None,
                version=self.config.STATA_DTA_VERSION
            )
            
            logger.info(f"Output saved successfully: {output_file}")
            
        except Exception as e:
            logger.error(f"Error saving output: {e}")
            raise
    
    def get_status(self) -> Dict:
        """Get current pipeline status"""
        return {
            "run_id": self.current_run_id,
            "version_id": self.current_version["version_id"] if self.current_version else None,
            "stages": {s.stage_name: s.get_status() for s in self.stages},
            "metadata": self.metadata
        }
    
    def get_version_history(self, limit: int = 10) -> list:
        """Get version history"""
        return self.version_manager.get_version_history(limit)
    
    def _save_pipeline_state(self):
        """Save current pipeline state to disk"""
        if not self.initialized or not self.current_version:
            return
        
        version_id = self.metadata.get("version_id")
        run_id = self.metadata.get("run_id")
        
        if not version_id or not run_id:
            return
        
        # Get stage statuses
        stage_statuses = {}
        for stage in self.stages:
            stage_statuses[stage.stage_name] = stage.get_status()
        
        # Save state
        self.state_manager.save_state(
            version_id=version_id,
            run_id=run_id,
            metadata=self.metadata,
            stage_statuses=stage_statuses,
            initialized=self.initialized,
            current_df=self.current_df
        )
    
    def restore_from_saved_state(self) -> bool:
        """Restore pipeline from saved state
        
        Returns:
            True if state was restored, False if no state exists
        """
        state = self.state_manager.load_state()
        if not state:
            return False
        
        try:
            # Restore basic attributes
            self.current_run_id = state.get("run_id")
            version_id = state.get("version_id")
            self.metadata = state.get("metadata", {})
            self.initialized = state.get("initialized", False)
            
            # Restore dataframe
            self.current_df = state.get("dataframe")
            if self.current_df is not None:
                self.original_df = self.current_df.copy()
            
            # Restore version info
            if version_id:
                self.current_version = self.version_manager.get_version(version_id)
                if not self.current_version:
                    logger.warning(f"Version {version_id} not found in version manager")
            
            # Recreate stages and restore their status
            stage1 = Stage1_Ingestion("Stage 1: Ingestion", self.config.CLEANING)
            stage2 = Stage2_Cleaning("Stage 2: Cleaning", self.config.CLEANING)
            stage3 = Stage3_Transformation("Stage 3: Transformation", self.config.TRANSFORMATION)
            stage4 = Stage4_QualityChecks("Stage 4: Quality Checks", self.config.QUALITY_CHECKS)
            stage5 = Stage5_BoxUpload("Stage 5: Box Upload", {"box_config": self.config.BOX_CONFIG})
            
            self.stages = [stage1, stage2, stage3, stage4, stage5]
            
            # Restore stage statuses
            stage_statuses = state.get("stage_statuses", {})
            for stage in self.stages:
                if stage.stage_name in stage_statuses:
                    saved_status = stage_statuses[stage.stage_name]
                    stage.status = saved_status.get("status", "pending")
                    stage.errors = saved_status.get("errors", [])
                    stage.warnings = saved_status.get("warnings", [])
                    stage.output_info = saved_status.get("output_info", {})
            
            logger.info(f"Pipeline state restored: version_id={version_id}, run_id={self.current_run_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error restoring pipeline state: {e}", exc_info=True)
            return False
    
    def clear_saved_state(self) -> bool:
        """Clear saved pipeline state"""
        return self.state_manager.clear_state()
    
    def _clean_metadata_for_json(self, obj):
        """Clean metadata for JSON serialization"""
        if isinstance(obj, dict):
            return {key: self._clean_metadata_for_json(value) for key, value in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [self._clean_metadata_for_json(item) for item in obj]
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

