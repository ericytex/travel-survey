"""
Configuration settings for REDCap Data Pipeline
"""
import os
from pathlib import Path
from typing import Dict, Any
import json

class Config:
    """Pipeline configuration"""
    
    # Base paths
    BASE_DIR = Path(__file__).parent.parent
    DATA_DIR = BASE_DIR / "data"
    OUTPUT_DIR = BASE_DIR / "output"
    LOGS_DIR = BASE_DIR / "logs"
    METADATA_DIR = BASE_DIR / "metadata"
    STATE_DIR = BASE_DIR / "state"  # For pipeline state persistence

    # IMMRSEUG production data paths (read-only except final stage writes)
    IMMRSEUG_DIR = BASE_DIR / "IMMRSEUG"
    IMMRSEUG_UPLOADS_DIR = IMMRSEUG_DIR / "Immrse_Travel_Survey_data" / "uploads"
    
    # Create directories if they don't exist
    for dir_path in [DATA_DIR, OUTPUT_DIR, LOGS_DIR, METADATA_DIR, STATE_DIR]:
        dir_path.mkdir(exist_ok=True)
    
    # File patterns
    INPUT_CSV_PATTERN = "*.csv"
    INPUT_STATA_PATTERN = "*.dta"
    STATA_DTA_VERSION = 14  # Export .dta files compatible with Stata 14
    
    # Box Storage Configuration
    BOX_CONFIG = {
        "client_id": os.getenv("BOX_CLIENT_ID", ""),
        "client_secret": os.getenv("BOX_CLIENT_SECRET", ""),
        "access_token": os.getenv("BOX_ACCESS_TOKEN", ""),
        "folder_id": os.getenv("BOX_FOLDER_ID", ""),
        "upload_path": "REDCap_Exports/"
    }
    
    # Pipeline settings
    PIPELINE = {
        "enable_versioning": True,
        "version_format": "v{timestamp}_{run_id}",
        "keep_previous_versions": True,
        "max_versions_to_keep": 10,
        "cumulative_updates": True,  # Merge with previous version
    }
    
    # Data cleaning settings
    CLEANING = {
        "remove_duplicates": True,
        "handle_missing_values": True,
        "missing_value_threshold": 0.5,  # Drop columns with >50% missing
        "outlier_detection": True,
        "outlier_method": "iqr",  # or "zscore"
        "outlier_threshold": 3.0,
        "normalize_dates": True,
        "standardize_text": True,
        "save_output_after_stage1": True,  # Save output file after Stage 1 completion (for Stage 3 append)
        "save_output_after_stage2": True,  # Save output file after Stage 2 completion
        "filter_record_id_gt_374": False,  # Filter to record_id > 374 (from do-file, but may be too restrictive)
    }
    
    # Transformation settings
    TRANSFORMATION = {
        "convert_data_types": True,
        "create_derived_variables": True,
        "apply_value_labels": True,
        "standardize_variable_names": True,
        "max_variable_name_length": 32,  # Stata limit
    }
    
    # Quality check settings
    QUALITY_CHECKS = {
        "check_completeness": True,
        "check_consistency": True,
        "check_valid_ranges": True,
        "generate_quality_report": True,
    }
    
    # Logging
    LOGGING = {
        "level": "INFO",
        "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        "file": LOGS_DIR / "pipeline.log",
        "max_bytes": 10 * 1024 * 1024,  # 10MB
        "backup_count": 5,
    }
    
    # Web UI
    WEB_UI = {
        "host": "0.0.0.0",
        "port": 5000,
        "debug": False,
        "secret_key": os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-in-production"),
    }
    
    @classmethod
    def load_from_file(cls, config_path: Path) -> Dict[str, Any]:
        """Load configuration from JSON file"""
        if config_path.exists():
            with open(config_path, 'r') as f:
                return json.load(f)
        return {}
    
    @classmethod
    def save_to_file(cls, config_dict: Dict[str, Any], config_path: Path):
        """Save configuration to JSON file"""
        with open(config_path, 'w') as f:
            json.dump(config_dict, f, indent=2)

