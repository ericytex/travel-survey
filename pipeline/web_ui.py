"""
Web UI for pipeline monitoring
"""
from flask import Flask, render_template, jsonify, request, send_file, Response
from pathlib import Path
import threading
import os
import uuid
import queue
import logging
import time
import re
from werkzeug.utils import secure_filename
from io import StringIO

from .config import Config
from .pipeline import Pipeline
import pyreadstat
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)

# Global pipeline instance and status
pipeline_instance = None
pipeline_status = {
    "running": False,
    "current_run": None,
    "history": [],
    "uploaded_file": None,
    "uploaded_do_file": None,  # For REDCap .do files
    "initialized": False
}

# Log buffer for real-time log streaming
log_buffer = []

def _clean_for_json(obj):
    """Recursively clean object for JSON serialization"""
    if isinstance(obj, dict):
        return {key: _clean_for_json(value) for key, value in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [_clean_for_json(item) for item in obj]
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
    elif isinstance(obj, (pd.Timestamp, pd.Period)):
        return str(obj)
    elif hasattr(pd, 'isna') and pd.isna(obj):
        return None
    else:
        return obj

def create_app():
    """Create and configure Flask app"""
    base_dir = Path(__file__).parent.parent
    app = Flask(__name__, 
                template_folder=str(base_dir / "templates"),
                static_folder=str(base_dir / "static"))
    app.config['SECRET_KEY'] = Config.WEB_UI['secret_key']
    
    @app.route('/')
    def index():
        """Main dashboard"""
        return render_template('dashboard.html')
    
    @app.route('/api/status')
    def get_status():
        """Get current pipeline status"""
        global pipeline_instance, pipeline_status
        
        # Check for saved state if no instance exists
        has_saved_state = False
        if not pipeline_instance:
            from .pipeline import Pipeline
            temp_pipeline = Pipeline()
            has_saved_state = temp_pipeline.state_manager.load_state() is not None
        
        if pipeline_instance:
            status = pipeline_instance.get_status()
            # Clean status to ensure JSON serializability
            status = _clean_for_json(status)
        else:
            status = {"status": "idle"}
        
        # Get version history
        if pipeline_instance:
            history = pipeline_instance.get_version_history(limit=20)
            history = _clean_for_json(history)
        else:
            history = []
        
        return jsonify({
            "status": status,
            "history": history,
            "running": pipeline_status["running"],
            "has_saved_state": has_saved_state
        })
    
    @app.route('/api/upload', methods=['POST'])
    def upload_file():
        """Upload file(s) for processing
        
        Accepts:
        - Single file: CSV or Stata (.dta) file
        - Two files: REDCap NOHDRS CSV file + STATA .do file
        """
        global pipeline_status
        
        # Check for main file (CSV or .dta)
        if 'file' not in request.files:
            return jsonify({"error": "No file provided"}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({"error": "No file selected"}), 400
        
        # Validate file extension
        filename = secure_filename(file.filename)
        if not (filename.endswith('.csv') or filename.endswith('.dta')):
            return jsonify({"error": "Invalid file type. Only CSV and Stata (.dta) files are allowed"}), 400
        
        # Check if this is a NOHDRS CSV file
        is_nohdrs = 'NOHDRS' in filename.upper()
        do_file = None
        do_file_path = None
        
        # If NOHDRS CSV, check for .do file
        if is_nohdrs:
            if 'do_file' in request.files:
                do_file = request.files['do_file']
                if do_file.filename == '':
                    return jsonify({
                        "error": "REDCap NOHDRS CSV files require a STATA .do file. Please upload both files."
                    }), 400
                
                do_filename = secure_filename(do_file.filename)
                if not do_filename.endswith('.do'):
                    return jsonify({"error": "The second file must be a STATA .do file (.do extension)"}), 400
        
        # Save uploaded file to data directory
        upload_dir = Config.DATA_DIR
        upload_dir.mkdir(exist_ok=True)
        
        # Generate unique filename to avoid conflicts
        unique_filename = f"{uuid.uuid4().hex[:8]}_{filename}"
        input_path = upload_dir / unique_filename
        file.save(str(input_path))
        
        # Save .do file if provided
        if do_file:
            # Use same UUID prefix to keep files together
            unique_do_filename = f"{uuid.uuid4().hex[:8]}_{do_filename}"
            do_file_path = upload_dir / unique_do_filename
            do_file.save(str(do_file_path))
        
        # Store uploaded file path(s)
        pipeline_status["uploaded_file"] = str(input_path)
        pipeline_status["uploaded_do_file"] = str(do_file_path) if do_file_path else None
        pipeline_status["initialized"] = False
        
        response = {
            "message": "File uploaded successfully",
            "file_path": str(input_path),
            "filename": filename,
            "is_redcap_nohdrs": is_nohdrs
        }
        
        if do_file_path:
            response["do_file_path"] = str(do_file_path)
            response["do_filename"] = do_filename
            response["message"] = "Files uploaded successfully (CSV + .do file)"
        
        return jsonify(response)
    
    @app.route('/api/preview', methods=['GET'])
    def preview_file():
        """Preview uploaded file"""
        global pipeline_status
        
        if not pipeline_status.get("uploaded_file"):
            return jsonify({"error": "No file uploaded"}), 400
        
        file_path = Path(pipeline_status["uploaded_file"])
        if not file_path.exists():
            return jsonify({"error": "File not found"}), 404
        
        try:
            import pandas as pd
            from .redcap_parser import load_redcap_nohdrs_csv
            
            # Check if this is a NOHDRS CSV with uploaded .do file
            do_file_path = pipeline_status.get("uploaded_do_file")
            if "NOHDRS" in file_path.name.upper() and file_path.suffix == '.csv':
                if do_file_path and Path(do_file_path).exists():
                    # Load with .do file
                    df, _ = load_redcap_nohdrs_csv(file_path, Path(do_file_path))
                    df = df.head(100)  # Preview first 100 rows
                else:
                    return jsonify({
                        "error": "REDCap NOHDRS CSV file requires a STATA .do file. Please upload both files."
                    }), 400
            elif file_path.suffix == '.csv':
                df = pd.read_csv(file_path, nrows=100)  # Preview first 100 rows
            elif file_path.suffix == '.dta':
                df, _ = pyreadstat.read_dta(str(file_path))
                df = df.head(100)  # Preview first 100 rows
            else:
                return jsonify({"error": "Unsupported file type"}), 400
            
            return jsonify({
                "rows": len(df),
                "columns": len(df.columns),
                "column_names": list(df.columns),
                "preview": df.head(20).to_dict(orient='records'),  # First 20 rows
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()}
            })
        except FileNotFoundError as e:
            return jsonify({"error": f"File not found: {str(e)}"}), 404
        except ValueError as e:
            error_msg = str(e)
            # Provide more helpful error messages for common issues
            if "No variable names found" in error_msg or "variable names" in error_msg.lower():
                return jsonify({
                    "error": (
                        "Could not parse variable names from the .do file. "
                        "The file may be corrupted or in an unexpected format. "
                        "Please verify that the .do file is a valid REDCap export file."
                    )
                }), 400
            return jsonify({"error": f"Error reading file: {error_msg}"}), 400
        except Exception as e:
            import traceback
            logger.error(f"Unexpected error in preview_file: {e}\n{traceback.format_exc()}")
            return jsonify({"error": f"Error reading file: {str(e)}"}), 500
    
    @app.route('/api/view/stata', methods=['GET'])
    def view_stata_file():
        """View STATA file data"""
        file_path = request.args.get('file')
        if not file_path:
            return jsonify({"error": "File path required"}), 400
        
        file_path = Path(file_path)
        if not file_path.exists():
            return jsonify({"error": "File not found"}), 404
        
        if file_path.suffix.lower() != '.dta':
            return jsonify({"error": "File must be a STATA (.dta) file"}), 400
        
        try:
            import pandas as pd
            
            # Read STATA file
            df, meta = pyreadstat.read_dta(str(file_path))
            
            # Get pagination parameters
            page = int(request.args.get('page', 1))
            per_page = int(request.args.get('per_page', 50))
            start_idx = (page - 1) * per_page
            end_idx = start_idx + per_page
            
            # Get total rows
            total_rows = len(df)
            
            # Get paginated data
            df_page = df.iloc[start_idx:end_idx]
            
            # Convert to records (handle NaN values and Period objects)
            records = []
            for _, row in df_page.iterrows():
                record = {}
                for col in df.columns:
                    value = row[col]
                    # Convert NaN to None for JSON serialization
                    if pd.isna(value):
                        record[col] = None
                    elif isinstance(value, pd.Period):
                        # Convert Period to string
                        record[col] = str(value)
                    elif isinstance(value, pd.Timestamp):
                        # Convert Timestamp to ISO format string
                        record[col] = value.isoformat()
                    elif hasattr(value, 'item'):  # numpy scalar
                        record[col] = value.item()
                    else:
                        record[col] = value
                records.append(record)
            
            return jsonify({
                "total_rows": total_rows,
                "total_columns": len(df.columns),
                "page": page,
                "per_page": per_page,
                "total_pages": (total_rows + per_page - 1) // per_page,
                "column_names": list(df.columns),
                "data": records,
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "variable_labels": meta.column_labels if hasattr(meta, 'column_labels') and meta.column_labels else {}
            })
        except Exception as e:
            return jsonify({"error": f"Error reading STATA file: {str(e)}"}), 500
    
    @app.route('/api/export/codebook', methods=['GET'])
    def export_codebook():
        """Export the variable mapping codebook"""
        global pipeline_instance
        if not pipeline_instance or not pipeline_instance.metadata:
            return jsonify({"error": "Pipeline metadata not available"}), 400
        
        try:
            from .exports import generate_codebook
            import tempfile
            
            with tempfile.NamedTemporaryFile(suffix='.csv', delete=False) as tmp:
                tmp_path = Path(tmp.name)
                generate_codebook(pipeline_instance.metadata, tmp_path)
            
            return send_file(
                tmp_path,
                as_attachment=True,
                download_name="Variable_Mapping_Codebook.csv",
                mimetype='text/csv'
            )
        except Exception as e:
            logger.error(f"Error exporting codebook: {e}")
            return jsonify({"error": str(e)}), 500
    
    @app.route('/api/stage/<int:stage_number>/output', methods=['GET'])
    def get_stage_output(stage_number):
        """Get stage output data"""
        global pipeline_instance, pipeline_status
        
        if not pipeline_instance or not pipeline_status.get("initialized"):
            return jsonify({"error": "Pipeline not initialized"}), 400
        
        # Use stage snapshots (supports before/after comparisons)
        if stage_number == 0:
            if pipeline_instance.original_df is None:
                return jsonify({"error": "Original input data not available"}), 400
            df = pipeline_instance.original_df
            stage_name = "Original Input (Before Stage 1)"
            stage_status = "input"
        else:
            if stage_number < 1 or stage_number > len(pipeline_instance.stages):
                return jsonify({"error": "Invalid stage number"}), 400
            stage = pipeline_instance.stages[stage_number - 1]
            if stage.status == "pending":
                return jsonify({"error": "Stage has not been run yet"}), 400
            if not hasattr(pipeline_instance, "stage_dataframes") or stage_number not in pipeline_instance.stage_dataframes:
                return jsonify({"error": "Stage output snapshot not available yet"}), 400
            df = pipeline_instance.stage_dataframes[stage_number]
            stage_name = stage.stage_name
            stage_status = stage.status
        
        try:
            import pandas as pd
            
            # Get pagination and search parameters
            page = int(request.args.get('page', 1))
            per_page = int(request.args.get('per_page', 50))
            search_query = request.args.get('search', '').strip()
            
            # Apply search filter if provided
            if search_query:
                # Case-insensitive search across all columns
                mask = df.apply(lambda row: row.astype(str).str.contains(search_query, case=False, na=False).any(), axis=1)
                df_filtered = df[mask]
                logger.info(f"Search query '{search_query}' filtered {len(df)} rows to {len(df_filtered)} rows")
            else:
                df_filtered = df
            
            total_rows = len(df_filtered)
            total_pages = (total_rows + per_page - 1) // per_page if total_rows > 0 else 1
            
            start_idx = (page - 1) * per_page
            end_idx = start_idx + per_page
            
            # Get paginated data
            df_page = df_filtered.iloc[start_idx:end_idx]
            
            # Get value labels from metadata for display mapping
            redcap_meta = pipeline_instance.metadata.get("redcap_metadata", {})
            value_labels = redcap_meta.get("value_labels", {})
            
            # Convert to records (handle NaN values, Period objects, and Value Labels)
            records = []
            for _, row in df_page.iterrows():
                record = {}
                for col in df.columns:
                    value = row[col]
                    
                    # Apply value labels if available
                    display_value = value
                    if col in value_labels and value is not None:
                        # Value labels mapping {var_name: {code: label}}
                        mapping = value_labels[col]
                        
                        # Try matching as integer or string
                        try:
                            if value in mapping:
                                display_value = f"{mapping[value]} ({value})"
                            elif str(value) in mapping:
                                display_value = f"{mapping[str(value)]} ({value})"
                            elif isinstance(value, float) and not pd.isna(value) and int(value) in mapping:
                                display_value = f"{mapping[int(value)]} ({int(value)})"
                        except:
                            pass
                    
                    # Convert NaN to None for JSON serialization
                    if pd.isna(value):
                        record[col] = None
                    elif isinstance(value, pd.Period):
                        # Convert Period to string
                        record[col] = str(value)
                    elif isinstance(value, pd.Timestamp):
                        # Convert Timestamp to readable string
                        if value.hour == 0 and value.minute == 0 and value.second == 0:
                            record[col] = value.strftime("%Y-%m-%d")
                        else:
                            record[col] = value.strftime("%Y-%m-%d %H:%M:%S")
                    elif hasattr(value, 'item'):  # numpy scalar
                        record[col] = display_value.item() if hasattr(display_value, 'item') else display_value
                    else:
                        record[col] = display_value
                records.append(record)
            
            # Get stage status info (if not input stage)
            if stage_number == 0:
                output_info = {}
                warnings = []
                errors = []
            else:
                stage_status = stage.get_status()
                output_info = stage_status.get("output_info", {})
                warnings = stage_status.get("warnings", [])
                errors = stage_status.get("errors", [])
            
            return jsonify({
                "stage_number": stage_number,
                "stage_name": stage_name,
                "stage_status": stage_status,
                "total_rows": total_rows,
                "total_columns": len(df.columns),
                "page": page,
                "per_page": per_page,
                "total_pages": (total_rows + per_page - 1) // per_page,
                "column_names": list(df.columns),
                "data": records,
                "dtypes": {col: str(dtype) for col, dtype in df.dtypes.items()},
                "output_info": output_info,
                "warnings": warnings,
                "errors": errors
            })
        except Exception as e:
            return jsonify({"error": f"Error getting stage output: {str(e)}"}), 500

    @app.route('/api/stage3/deduplicate', methods=['POST'])
    def apply_stage3_deduplication():
        """Apply a duplicate-barcode strategy to Stage 3 output on demand."""
        global pipeline_instance, pipeline_status

        if pipeline_status.get("running"):
            return jsonify({"error": "Pipeline is currently running"}), 400
        if not pipeline_instance or not pipeline_status.get("initialized"):
            return jsonify({"error": "Pipeline not initialized"}), 400
        if not hasattr(pipeline_instance, "stage_dataframes") or 3 not in pipeline_instance.stage_dataframes:
            return jsonify({"error": "Stage 3 output not available. Run Stage 3 first."}), 400

        data = request.json or {}
        strategy = str(data.get("strategy", "review_only")).strip()
        allowed = {"review_only", "keep_first", "keep_latest_starttime", "prefer_stage2"}
        if strategy not in allowed:
            return jsonify({"error": f"Invalid strategy. Must be one of: {sorted(list(allowed))}"}), 400

        # review_only is a no-op; kept for explicit UX option parity
        if strategy == "review_only":
            return jsonify({
                "message": "No changes applied (review_only strategy).",
                "strategy": strategy,
                "rows_before": int(len(pipeline_instance.stage_dataframes[3])),
                "rows_after": int(len(pipeline_instance.stage_dataframes[3])),
                "rows_removed": 0
            })

        try:
            df = pipeline_instance.stage_dataframes[3].copy()
            if "barcode" not in df.columns:
                return jsonify({"error": "Cannot deduplicate: 'barcode' column not found in Stage 3 output."}), 400

            before_rows = int(len(df))
            duplicate_mask = df["barcode"].notna() & (df["barcode"] != "") & df["barcode"].duplicated(keep=False)
            duplicate_rows_before = int(duplicate_mask.sum())
            duplicate_groups_before = int(df.loc[duplicate_mask, "barcode"].nunique()) if duplicate_rows_before > 0 else 0

            if duplicate_rows_before == 0:
                return jsonify({
                    "message": "No duplicate barcodes found. Nothing to deduplicate.",
                    "strategy": strategy,
                    "rows_before": before_rows,
                    "rows_after": before_rows,
                    "rows_removed": 0,
                    "duplicate_rows_before": 0,
                    "duplicate_groups_before": 0
                })

            # Build sort keys according to strategy
            work = df.copy()
            work["_orig_order"] = np.arange(len(work))

            if strategy == "keep_latest_starttime":
                if "starttime" not in work.columns:
                    return jsonify({
                        "error": "Strategy keep_latest_starttime requires 'starttime' column."
                    }), 400
                work["_starttime_sort"] = pd.to_datetime(work["starttime"], errors="coerce")
                work = work.sort_values(
                    by=["barcode", "_starttime_sort", "_orig_order"],
                    ascending=[True, False, False],
                    na_position="last"
                )
                deduped = work.drop_duplicates(subset=["barcode"], keep="first")
            elif strategy == "prefer_stage2":
                # Infer Stage 2-appended rows from Stage 3 append metadata: base rows then appended Stage 2 rows.
                base_rows = None
                try:
                    s3_status = pipeline_instance.metadata.get("stages", {}).get("Stage 3: Transformation", {})
                    s3_output = s3_status.get("output_info", {}) if isinstance(s3_status, dict) else {}
                    append_op = s3_output.get("append_operation", {}) if isinstance(s3_output, dict) else {}
                    base_rows = int(append_op.get("base_rows")) if append_op.get("base_rows") is not None else None
                except Exception:
                    base_rows = None
                if base_rows is None:
                    return jsonify({
                        "error": "Could not infer Stage 2-appended rows for prefer_stage2. Re-run Stage 3 first."
                    }), 400

                work["_is_stage2"] = (work["_orig_order"] >= base_rows).astype(int)
                if "starttime" in work.columns:
                    work["_starttime_sort"] = pd.to_datetime(work["starttime"], errors="coerce")
                    work = work.sort_values(
                        by=["barcode", "_is_stage2", "_starttime_sort", "_orig_order"],
                        ascending=[True, False, False, False],
                        na_position="last"
                    )
                else:
                    work = work.sort_values(
                        by=["barcode", "_is_stage2", "_orig_order"],
                        ascending=[True, False, False]
                    )
                deduped = work.drop_duplicates(subset=["barcode"], keep="first")
            else:
                # keep_first
                deduped = work.drop_duplicates(subset=["barcode"], keep="first")

            # Keep original relative order of kept rows for readability
            deduped = deduped.sort_values(by="_orig_order").drop(
                columns=[c for c in ["_orig_order", "_starttime_sort", "_is_stage2"] if c in deduped.columns],
                errors="ignore"
            )

            after_rows = int(len(deduped))
            rows_removed = int(before_rows - after_rows)

            # Recompute duplicate stats after dedup
            post_dup_mask = deduped["barcode"].notna() & (deduped["barcode"] != "") & deduped["barcode"].duplicated(keep=False)
            duplicate_rows_after = int(post_dup_mask.sum())
            duplicate_groups_after = int(deduped.loc[post_dup_mask, "barcode"].nunique()) if duplicate_rows_after > 0 else 0

            # Persist into pipeline state used by UI
            pipeline_instance.stage_dataframes[3] = deduped.copy()
            pipeline_instance.current_df = deduped.copy()

            # Update Stage 3 status output_info for traceability
            for stg in pipeline_instance.stages:
                if getattr(stg, "stage_name", "") == "Stage 3: Transformation":
                    if not isinstance(stg.output_info, dict):
                        stg.output_info = {}
                    stg.output_info["deduplication_applied"] = {
                        "strategy": strategy,
                        "timestamp": pd.Timestamp.now().isoformat(),
                        "rows_before": before_rows,
                        "rows_after": after_rows,
                        "rows_removed": rows_removed,
                        "duplicate_rows_before": duplicate_rows_before,
                        "duplicate_groups_before": duplicate_groups_before,
                        "duplicate_rows_after": duplicate_rows_after,
                        "duplicate_groups_after": duplicate_groups_after
                    }
                    break

            # Update metadata and save state
            pipeline_instance.metadata.setdefault("stage3_postprocess", {})
            pipeline_instance.metadata["stage3_postprocess"]["deduplication_applied"] = {
                "strategy": strategy,
                "timestamp": pd.Timestamp.now().isoformat(),
                "rows_before": before_rows,
                "rows_after": after_rows,
                "rows_removed": rows_removed
            }
            pipeline_instance._save_pipeline_state()

            return jsonify({
                "message": "Stage 3 duplicate strategy applied successfully.",
                "strategy": strategy,
                "rows_before": before_rows,
                "rows_after": after_rows,
                "rows_removed": rows_removed,
                "duplicate_rows_before": duplicate_rows_before,
                "duplicate_groups_before": duplicate_groups_before,
                "duplicate_rows_after": duplicate_rows_after,
                "duplicate_groups_after": duplicate_groups_after
            })
        except Exception as e:
            logger.error(f"Error applying Stage 3 deduplication: {e}", exc_info=True)
            return jsonify({"error": f"Failed to apply Stage 3 deduplication: {str(e)}"}), 500
    
    @app.route('/api/initialize', methods=['POST'])
    def initialize_pipeline():
        """Initialize pipeline with uploaded file and automatically run Stage 1"""
        global pipeline_instance, pipeline_status
        
        if pipeline_status["running"]:
            return jsonify({"error": "Pipeline already running"}), 400
        
        if not pipeline_status.get("uploaded_file"):
            return jsonify({"error": "No file uploaded"}), 400
        
        input_path = Path(pipeline_status["uploaded_file"])
        if not input_path.exists():
            return jsonify({"error": "File not found"}), 404
        
        # Get optional .do file path
        do_file_path = None
        if pipeline_status.get("uploaded_do_file"):
            do_file_path = Path(pipeline_status["uploaded_do_file"])
            if not do_file_path.exists():
                return jsonify({"error": "Uploaded .do file not found"}), 404
        
        # Setup logging to capture pipeline logs
        log_handler = QueueLogHandler()
        log_handler.setLevel(logging.INFO)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        log_handler.setFormatter(formatter)
        
        # Add handler to all pipeline loggers
        pipeline_logger = logging.getLogger('pipeline')
        pipeline_pipeline_logger = logging.getLogger('pipeline.pipeline')
        pipeline_stages_logger = logging.getLogger('pipeline.stages')
        pipeline_loggers = [pipeline_logger, pipeline_pipeline_logger, pipeline_stages_logger]
        
        for logger in pipeline_loggers:
            logger.addHandler(log_handler)
            logger.setLevel(logging.INFO)
            logger.propagate = True
        
        # Clear log buffer for new run
        global log_buffer
        log_buffer = []
        
        try:
            # Initialize pipeline
            pipeline_instance = Pipeline()
            result = pipeline_instance.initialize_pipeline(input_path, do_file_path)
            pipeline_status["initialized"] = True
            
            # Store input file path in metadata for Stage 1
            pipeline_instance.metadata["input_file"] = str(input_path)
            if do_file_path:
                pipeline_instance.metadata["do_file"] = str(do_file_path)
            
            # Automatically run Stage 1 after successful initialization
            def run_stage1_in_background():
                global pipeline_instance, pipeline_status, log_buffer
                try:
                    pipeline_status["running"] = True
                    
                    # Log that we're starting Stage 1
                    logger.info("=" * 60)
                    logger.info("Starting Stage 1: Ingestion")
                    logger.info("=" * 60)
                    
                    # Run Stage 1
                    result = pipeline_instance.run_stage(1, None)
                    pipeline_status["current_run"] = result
                    
                    # Log completion
                    logger.info("=" * 60)
                    logger.info(f"Stage 1 completed with status: {result.get('status', 'unknown')}")
                    logger.info("=" * 60)
                    
                except Exception as e:
                    pipeline_status["error"] = str(e)
                    log_buffer.append(f"ERROR in Stage 1: {str(e)}")
                    logger.error(f"Stage 1 failed: {e}", exc_info=True)
                finally:
                    pipeline_status["running"] = False
                    # Remove handler from all loggers
                    for lg in pipeline_loggers:
                        if log_handler in lg.handlers:
                            lg.removeHandler(log_handler)
            
            # Start Stage 1 in background thread
            thread = threading.Thread(target=run_stage1_in_background)
            thread.daemon = True
            thread.start()
            
            return jsonify({
                "message": "Pipeline initialized. Running Stage 1...",
                "status": "initializing",
                "auto_stage_1": True,
                **result
            })
        except Exception as e:
            # Remove handler from all loggers on error
            for logger in pipeline_loggers:
                if log_handler in logger.handlers:
                    logger.removeHandler(log_handler)
            return jsonify({"error": f"Initialization failed: {str(e)}"}), 500
    
    @app.route('/api/run', methods=['POST'])
    def run_pipeline():
        """Start pipeline run"""
        global pipeline_instance, pipeline_status
        
        if pipeline_status["running"]:
            return jsonify({"error": "Pipeline already running"}), 400
        
        # Check if file was uploaded
        if 'file' in request.files:
            file = request.files['file']
            if file.filename == '':
                return jsonify({"error": "No file selected"}), 400
            
            # Validate file extension
            filename = secure_filename(file.filename)
            if not (filename.endswith('.csv') or filename.endswith('.dta')):
                return jsonify({"error": "Invalid file type. Only CSV and Stata (.dta) files are allowed"}), 400
            
            # Check if this is a NOHDRS CSV file
            is_nohdrs = 'NOHDRS' in filename.upper()
            do_file = None
            do_file_path = None
            
            # If NOHDRS CSV, check for .do file
            if is_nohdrs:
                if 'do_file' in request.files:
                    do_file = request.files['do_file']
                    if do_file.filename == '':
                        return jsonify({
                            "error": "REDCap NOHDRS CSV files require a STATA .do file. Please upload both files."
                        }), 400
                    
                    do_filename = secure_filename(do_file.filename)
                    if not do_filename.endswith('.do'):
                        return jsonify({"error": "The second file must be a STATA .do file (.do extension)"}), 400
            
            # Save uploaded file to data directory
            upload_dir = Config.DATA_DIR
            upload_dir.mkdir(exist_ok=True)
            
            # Generate unique filename to avoid conflicts
            file_ext = Path(filename).suffix
            unique_filename = f"{uuid.uuid4().hex[:8]}_{filename}"
            input_path = upload_dir / unique_filename
            file.save(str(input_path))
            
            # Save .do file if provided
            if do_file:
                unique_do_filename = f"{uuid.uuid4().hex[:8]}_{do_filename}"
                do_file_path = upload_dir / unique_do_filename
                do_file.save(str(do_file_path))
                pipeline_status["uploaded_do_file"] = str(do_file_path)
            
            pipeline_status["uploaded_file"] = str(input_path)
            output_file = request.form.get('output_file', '')
        else:
            # Fallback to path-based input (for backward compatibility)
            data = request.json or {}
            input_file = data.get('input_file')
            output_file = data.get('output_file', '')
            
            if not input_file:
                return jsonify({"error": "No file uploaded or input_file provided"}), 400
            
            input_path = Path(input_file)
            if not input_path.exists():
                return jsonify({"error": f"File not found: {input_file}"}), 404
        
        # Setup logging to capture pipeline logs
        log_handler = QueueLogHandler()
        log_handler.setLevel(logging.INFO)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        log_handler.setFormatter(formatter)
        
        # Add handler to all pipeline loggers
        pipeline_logger = logging.getLogger('pipeline')
        pipeline_pipeline_logger = logging.getLogger('pipeline.pipeline')
        pipeline_stages_logger = logging.getLogger('pipeline.stages')
        
        # Add handler to all relevant loggers
        for logger in [pipeline_logger, pipeline_pipeline_logger, pipeline_stages_logger]:
            logger.addHandler(log_handler)
            logger.setLevel(logging.INFO)
            # Ensure logs propagate
            logger.propagate = True
        
        # Clear log buffer for new run
        global log_buffer
        log_buffer = []
        
        # Run pipeline in background thread
        def run_in_background():
            global pipeline_instance, pipeline_status, log_buffer
            pipeline_loggers = [pipeline_logger, pipeline_pipeline_logger, pipeline_stages_logger]
            
            # Ensure logging is configured
            import logging
            root_logger = logging.getLogger()
            if not root_logger.handlers:
                # Setup basic logging if not already configured
                from .config import Config
                log_file = Config.LOGS_DIR / "pipeline.log"
                log_file.parent.mkdir(exist_ok=True)
                file_handler = logging.FileHandler(log_file)
                file_handler.setLevel(logging.INFO)
                file_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
                root_logger.addHandler(file_handler)
                root_logger.setLevel(logging.INFO)
            
            try:
                pipeline_status["running"] = True
                
                # Get optional .do file path
                do_file_path = None
                if pipeline_status.get("uploaded_do_file"):
                    do_file_path = Path(pipeline_status["uploaded_do_file"])
                    if not do_file_path.exists():
                        log_buffer.append(f"WARNING: Uploaded .do file not found: {do_file_path}")
                        do_file_path = None
                
                # Get .do file path if available
                do_file_path_obj = None
                if do_file_path:
                    do_file_path_obj = Path(do_file_path)
                elif pipeline_status.get("uploaded_do_file"):
                    do_file_path_obj = Path(pipeline_status["uploaded_do_file"])
                    if not do_file_path_obj.exists():
                        log_buffer.append(f"WARNING: Uploaded .do file not found: {do_file_path_obj}")
                        do_file_path_obj = None
                
                # Use existing initialized pipeline or create new one
                if not pipeline_instance or not pipeline_status.get("initialized"):
                    pipeline_instance = Pipeline()
                    pipeline_instance.initialize_pipeline(input_path, do_file_path_obj)
                    pipeline_status["initialized"] = True
                
                result = pipeline_instance.run(input_path, output_path, do_file_path_obj)
                
                pipeline_status["current_run"] = result
                pipeline_status["history"].insert(0, result)
                
            except Exception as e:
                pipeline_status["error"] = str(e)
                log_buffer.append(f"ERROR: {str(e)}")
            finally:
                pipeline_status["running"] = False
                # Remove handler from all loggers
                for logger in pipeline_loggers:
                    if log_handler in logger.handlers:
                        logger.removeHandler(log_handler)
        
        thread = threading.Thread(target=run_in_background)
        thread.daemon = True
        thread.start()
        
        return jsonify({"message": "Pipeline started", "status": "running"})
    
    @app.route('/api/run/stage/<int:stage_number>', methods=['POST'])
    def run_stage(stage_number):
        """Run a single stage"""
        global pipeline_instance, pipeline_status
        
        if pipeline_status["running"]:
            return jsonify({"error": "Pipeline already running"}), 400
        
        if not pipeline_status.get("initialized"):
            return jsonify({"error": "Pipeline not initialized"}), 400
        
        data = request.json or {}
        output_file = data.get('output_file', '')
        output_path = Path(output_file) if output_file else None
        
        # Setup logging
        log_handler = QueueLogHandler()
        log_handler.setLevel(logging.INFO)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        log_handler.setFormatter(formatter)
        
        pipeline_logger = logging.getLogger('pipeline')
        pipeline_pipeline_logger = logging.getLogger('pipeline.pipeline')
        pipeline_stages_logger = logging.getLogger('pipeline.stages')
        pipeline_loggers = [pipeline_logger, pipeline_pipeline_logger, pipeline_stages_logger]
        
        for logger in pipeline_loggers:
            logger.addHandler(log_handler)
            logger.setLevel(logging.INFO)
            logger.propagate = True
        
        global log_buffer
        log_buffer = []
        
        def run_in_background():
            global pipeline_status, log_buffer
            try:
                pipeline_status["running"] = True
                result = pipeline_instance.run_stage(stage_number, output_path)
                pipeline_status["current_run"] = result
            except Exception as e:
                pipeline_status["error"] = str(e)
                log_buffer.append(f"ERROR: {str(e)}")
            finally:
                pipeline_status["running"] = False
                for logger in pipeline_loggers:
                    if log_handler in logger.handlers:
                        logger.removeHandler(log_handler)
        
        thread = threading.Thread(target=run_in_background)
        thread.daemon = True
        thread.start()
        
        return jsonify({"message": f"Stage {stage_number} started", "status": "running"})
    
    @app.route('/api/run/from/<int:start_stage>', methods=['POST'])
    def run_stages_from(start_stage):
        """Run stages from a starting stage to the end"""
        global pipeline_instance, pipeline_status
        
        if pipeline_status["running"]:
            return jsonify({"error": "Pipeline already running"}), 400
        
        if not pipeline_status.get("initialized"):
            return jsonify({"error": "Pipeline not initialized"}), 400
        
        data = request.json or {}
        output_file = data.get('output_file', '')
        output_path = Path(output_file) if output_file else None
        
        # Setup logging
        log_handler = QueueLogHandler()
        log_handler.setLevel(logging.INFO)
        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        log_handler.setFormatter(formatter)
        
        pipeline_logger = logging.getLogger('pipeline')
        pipeline_pipeline_logger = logging.getLogger('pipeline.pipeline')
        pipeline_stages_logger = logging.getLogger('pipeline.stages')
        pipeline_loggers = [pipeline_logger, pipeline_pipeline_logger, pipeline_stages_logger]
        
        for logger in pipeline_loggers:
            logger.addHandler(log_handler)
            logger.setLevel(logging.INFO)
            logger.propagate = True
        
        global log_buffer
        log_buffer = []
        
        def run_in_background():
            global pipeline_status, log_buffer
            try:
                pipeline_status["running"] = True
                result = pipeline_instance.run_stages_from(start_stage, output_path)
                pipeline_status["current_run"] = result
                pipeline_status["history"].insert(0, result)
            except Exception as e:
                pipeline_status["error"] = str(e)
                log_buffer.append(f"ERROR: {str(e)}")
            finally:
                pipeline_status["running"] = False
                for logger in pipeline_loggers:
                    if log_handler in logger.handlers:
                        logger.removeHandler(log_handler)
        
        thread = threading.Thread(target=run_in_background)
        thread.daemon = True
        thread.start()
        
        return jsonify({"message": f"Stages from {start_stage} started", "status": "running"})
    
    @app.route('/api/status/stages', methods=['GET'])
    def get_stage_status():
        """Get current stage statuses"""
        global pipeline_instance, pipeline_status
        
        if not pipeline_instance or not pipeline_status.get("initialized"):
            return jsonify({"stages": [], "initialized": False})
        
        stages_info = []
        for i, stage in enumerate(pipeline_instance.stages, 1):
            stages_info.append({
                "number": i,
                "name": stage.stage_name,
                "status": stage.status
            })
        
        # Calculate comparison stats if original data is available
        comparison_stats = None
        label_changes = None
        if pipeline_instance.original_df is not None and pipeline_instance.current_df is not None:
            original_cols = set(pipeline_instance.original_df.columns)
            current_cols = set(pipeline_instance.current_df.columns)
            
            added_cols = current_cols - original_cols
            removed_cols = original_cols - current_cols
            common_cols = original_cols & current_cols
            
            comparison_stats = {
                "rows_before": len(pipeline_instance.original_df),
                "rows_after": len(pipeline_instance.current_df),
                "columns_before": len(pipeline_instance.original_df.columns),
                "columns_after": len(pipeline_instance.current_df.columns),
                "columns_added": len(added_cols),
                "columns_removed": len(removed_cols),
                "columns_common": len(common_cols),
                "added_column_names": list(added_cols),
                "removed_column_names": list(removed_cols)
            }
            
            # Extract label information from metadata
            redcap_metadata = pipeline_instance.metadata.get("redcap_metadata", {})
            variable_labels = redcap_metadata.get("variable_labels", {})
            value_labels = redcap_metadata.get("value_labels", {})
            
            # Get original labels for comparison
            original_labels = pipeline_instance.original_labels or {}
            original_var_labels = original_labels.get("variable_labels", {}) if original_labels else {}
            original_val_labels = original_labels.get("value_labels", {}) if original_labels else {}
            
            # Compare labels to find what's being replaced
            label_replacements = {}
            label_additions = {}
            value_label_replacements = {}
            value_label_additions = {}
            
            # Compare variable labels
            for var_name, new_label in variable_labels.items():
                if var_name in original_var_labels:
                    old_label = original_var_labels[var_name]
                    if old_label != new_label:
                        label_replacements[var_name] = {
                            "old": old_label,
                            "new": new_label
                        }
                else:
                    label_additions[var_name] = new_label
            
            # Compare value labels
            for var_name, new_value_labels in value_labels.items():
                if var_name in original_val_labels:
                    old_value_labels = original_val_labels[var_name]
                    # Check if any values changed
                    changed_values = {}
                    for value, new_label in new_value_labels.items():
                        if value in old_value_labels:
                            if old_value_labels[value] != new_label:
                                changed_values[value] = {
                                    "old": old_value_labels[value],
                                    "new": new_label
                                }
                        else:
                            if var_name not in value_label_additions:
                                value_label_additions[var_name] = {}
                            value_label_additions[var_name][value] = new_label
                    
                    if changed_values:
                        value_label_replacements[var_name] = changed_values
                else:
                    value_label_additions[var_name] = new_value_labels
            
            # Build label changes summary
            if variable_labels or value_labels:
                label_changes = {
                    "variable_labels": variable_labels,
                    "value_labels": value_labels,
                    "original_variable_labels": original_var_labels,
                    "original_value_labels": original_val_labels,
                    "variables_with_labels": len(variable_labels),
                    "variables_with_value_labels": len(value_labels),
                    "total_labels_added": len(variable_labels) + sum(len(vl) for vl in value_labels.values()),
                    "label_replacements": label_replacements,
                    "label_additions": label_additions,
                    "value_label_replacements": value_label_replacements,
                    "value_label_additions": value_label_additions,
                    "has_original_labels": len(original_var_labels) > 0 or len(original_val_labels) > 0
                }
        
        return jsonify({
            "stages": stages_info,
            "initialized": True,
            "current_df_rows": len(pipeline_instance.current_df) if pipeline_instance.current_df is not None else 0,
            "current_df_columns": len(pipeline_instance.current_df.columns) if pipeline_instance.current_df is not None else 0,
            "original_df_rows": len(pipeline_instance.original_df) if pipeline_instance.original_df is not None else 0,
            "original_df_columns": len(pipeline_instance.original_df.columns) if pipeline_instance.original_df is not None else 0,
            "comparison_stats": comparison_stats,
            "label_changes": label_changes
        })
    
    @app.route('/api/versions')
    def get_versions():
        """Get version history"""
        global pipeline_instance
        
        if pipeline_instance:
            versions = pipeline_instance.get_version_history(limit=50)
        else:
            versions = []
        
        return jsonify({"versions": versions})
    
    @app.route('/api/version/<version_id>')
    def get_version(version_id):
        """Get specific version details"""
        global pipeline_instance
        
        if pipeline_instance:
            version = pipeline_instance.version_manager.get_version(version_id)
            if version:
                return jsonify(version)
        
        return jsonify({"error": "Version not found"}), 404
    
    @app.route('/api/download/<version_id>')
    def download_file(version_id):
        """Download output file for version"""
        global pipeline_instance
        
        if pipeline_instance:
            version = pipeline_instance.version_manager.get_version(version_id)
            if version and version.get("output_file"):
                file_path = Path(version["output_file"])
                if file_path.exists():
                    return send_file(str(file_path), as_attachment=True)
        
        return jsonify({"error": "File not found"}), 404
    
    @app.route('/api/download/current', methods=['GET'])
    def download_current_output():
        """Download current pipeline output file"""
        global pipeline_instance, pipeline_status
        
        if not pipeline_instance or not pipeline_status.get("initialized"):
            return jsonify({"error": "Pipeline not initialized"}), 400
        
        output_file = pipeline_instance.metadata.get("output_file")
        if not output_file:
            return jsonify({"error": "No output file available"}), 404
        
        file_path = Path(output_file)
        if not file_path.exists():
            return jsonify({"error": "Output file not found"}), 404
        
        try:
            return send_file(str(file_path), as_attachment=True, download_name=file_path.name)
        except Exception as e:
            logger.error(f"Error downloading file: {e}", exc_info=True)
            return jsonify({"error": f"Error downloading file: {str(e)}"}), 500
    
    @app.route('/api/logs')
    def get_logs():
        """Get recent logs from log file"""
        log_file = Config.LOGS_DIR / "pipeline.log"
        if log_file.exists():
            with open(log_file, 'r') as f:
                lines = f.readlines()
                return jsonify({"logs": lines[-100:]})  # Last 100 lines
        return jsonify({"logs": []})
    
    @app.route('/api/logs/stream')
    def stream_logs():
        """Stream real-time logs from current pipeline run"""
        global log_buffer
        
        # Primary source: Read from log file (this has all the formatted logs)
        log_file = Config.LOGS_DIR / "pipeline.log"
        logs = []
        
        if log_file.exists():
            try:
                with open(log_file, 'r', encoding='utf-8') as f:
                    file_lines = f.readlines()
                    # Filter for pipeline.pipeline and pipeline.stages logs only
                    for line in file_lines:
                        line_stripped = line.rstrip('\n\r')  # Remove trailing newlines
                        # Only include pipeline.pipeline and pipeline.stages logs
                        if 'pipeline.pipeline' in line_stripped or 'pipeline.stages' in line_stripped:
                            logs.append(line_stripped)
            except Exception:
                pass  # Ignore file read errors
        
        # Also add any logs from buffer that might not be in file yet
        existing_logs_set = set(logs)
        for log_line in log_buffer:
            if log_line and log_line not in existing_logs_set:
                logs.append(log_line)
        
        return jsonify({"logs": logs[-200:]})  # Return last 200 log entries
    
    @app.route('/api/restore', methods=['POST'])
    def restore_state():
        """Restore pipeline from saved state"""
        global pipeline_instance, pipeline_status
        
        if pipeline_status["running"]:
            return jsonify({"error": "Pipeline is currently running"}), 400
        
        if pipeline_instance and pipeline_status.get("initialized"):
            return jsonify({"error": "Pipeline already initialized. Clear state first if you want to restore."}), 400
        
        try:
            from .pipeline import Pipeline
            pipeline_instance = Pipeline()
            restored = pipeline_instance.restore_from_saved_state()
            
            if restored:
                pipeline_status["initialized"] = True
                # Try to restore uploaded file info from metadata
                input_file = pipeline_instance.metadata.get("input_file")
                if input_file and Path(input_file).exists():
                    pipeline_status["uploaded_file"] = input_file
                
                do_file = pipeline_instance.metadata.get("do_file")
                if do_file and Path(do_file).exists():
                    pipeline_status["uploaded_do_file"] = do_file
                
                return jsonify({
                    "message": "Pipeline state restored successfully",
                    "version_id": pipeline_instance.metadata.get("version_id"),
                    "run_id": pipeline_instance.metadata.get("run_id"),
                    "initialized": True,
                    "output_file": pipeline_instance.metadata.get("output_file"),
                    "stages": [
                        {
                            "number": i + 1,
                            "name": stage.stage_name,
                            "status": stage.status
                        }
                        for i, stage in enumerate(pipeline_instance.stages)
                    ]
                })
            else:
                return jsonify({"error": "No saved state found"}), 404
                
        except Exception as e:
            logger.error(f"Error restoring pipeline state: {e}", exc_info=True)
            return jsonify({"error": f"Failed to restore state: {str(e)}"}), 500
    
    @app.route('/api/clear-state', methods=['POST'])
    def clear_state():
        """Clear saved pipeline state and reset pipeline"""
        global pipeline_instance, pipeline_status
        
        if pipeline_status["running"]:
            return jsonify({"error": "Pipeline is currently running"}), 400
        
        try:
            # Clear saved state
            if pipeline_instance:
                cleared = pipeline_instance.clear_saved_state()
            else:
                from .pipeline import Pipeline
                temp_pipeline = Pipeline()
                cleared = temp_pipeline.clear_saved_state()
            
            if cleared:
                # Reset pipeline status
                pipeline_status["initialized"] = False
                pipeline_status["uploaded_file"] = None
                pipeline_status["uploaded_do_file"] = None
                pipeline_status["current_run"] = None
                pipeline_status["error"] = None
                pipeline_instance = None
                
                logger.info("Pipeline state cleared - reset to initial state")
                return jsonify({"message": "Pipeline state cleared successfully"})
            else:
                return jsonify({"error": "Failed to clear state"}), 500
                
        except Exception as e:
            logger.error(f"Error clearing pipeline state: {e}", exc_info=True)
            return jsonify({"error": f"Failed to clear state: {str(e)}"}), 500
    
    return app


class QueueLogHandler(logging.Handler):
    """Custom log handler that captures logs to a buffer"""
    def __init__(self):
        super().__init__()
        global log_buffer
        self.buffer = log_buffer
    
    def emit(self, record):
        """Emit a log record"""
        try:
            msg = self.format(record)
            global log_buffer
            log_buffer.append(msg)
            # Keep only last 500 lines
            if len(log_buffer) > 500:
                log_buffer = log_buffer[-500:]
        except Exception:
            self.handleError(record)

