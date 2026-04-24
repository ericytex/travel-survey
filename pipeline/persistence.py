"""
Persistence module for saving and loading pipeline state
"""
import json
import pickle
from pathlib import Path
from typing import Dict, Optional, Any
from datetime import datetime
import pandas as pd
import numpy as np
import logging

logger = logging.getLogger(__name__)

class PipelineStateManager:
    """Manages saving and loading of pipeline state for recovery"""
    
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.state_dir.mkdir(exist_ok=True)
        self.state_file = state_dir / "pipeline_state.json"
        self.checkpoint_dir = state_dir / "checkpoints"
        self.checkpoint_dir.mkdir(exist_ok=True)
    
    def save_state(self, version_id: str, run_id: str, metadata: Dict, 
                   stage_statuses: Dict, initialized: bool, 
                   current_df: Optional[pd.DataFrame] = None) -> bool:
        """Save pipeline state to disk
        
        Args:
            version_id: Current version ID
            run_id: Current run ID
            metadata: Pipeline metadata
            stage_statuses: Status of each stage
            initialized: Whether pipeline is initialized
            current_df: Current dataframe (optional, saved separately)
        
        Returns:
            True if successful, False otherwise
        """
        try:
            # Save dataframe separately as parquet (more efficient than pickle)
            df_path = None
            if current_df is not None:
                # Try parquet first (more efficient), fallback to pickle
                try:
                    import pyarrow
                    df_path = self.checkpoint_dir / f"{version_id}_dataframe.parquet"
                    current_df.to_parquet(df_path, engine='pyarrow', compression='snappy')
                    logger.info(f"Saved dataframe checkpoint (parquet): {df_path}")
                except (ImportError, Exception) as e:
                    # Fallback to pickle if parquet fails or not available
                    logger.debug(f"Parquet not available or failed: {e}, using pickle")
                    df_path = self.checkpoint_dir / f"{version_id}_dataframe.pkl"
                    with open(df_path, 'wb') as f:
                        pickle.dump(current_df, f)
                    logger.info(f"Saved dataframe checkpoint (pickle): {df_path}")
            
            # Prepare state dictionary
            state = {
                "version_id": version_id,
                "run_id": run_id,
                "metadata": self._clean_for_json(metadata),
                "stage_statuses": self._clean_for_json(stage_statuses),
                "initialized": initialized,
                "dataframe_path": str(df_path) if df_path else None,
                "saved_at": datetime.now().isoformat()
            }
            
            # Save state JSON
            with open(self.state_file, 'w') as f:
                json.dump(state, f, indent=2, default=self._json_serializer)
            
            logger.info(f"Pipeline state saved: version_id={version_id}, run_id={run_id}")
            return True
            
        except Exception as e:
            logger.error(f"Error saving pipeline state: {e}", exc_info=True)
            return False
    
    def load_state(self) -> Optional[Dict[str, Any]]:
        """Load pipeline state from disk
        
        Returns:
            Dictionary with state information, or None if no state exists
        """
        if not self.state_file.exists():
            logger.debug("No saved pipeline state found")
            return None
        
        try:
            with open(self.state_file, 'r') as f:
                state = json.load(f)
            
            # Load dataframe if path exists
            df = None
            df_path = state.get("dataframe_path")
            if df_path and Path(df_path).exists():
                try:
                    if df_path.endswith('.parquet'):
                        try:
                            import pyarrow
                            df = pd.read_parquet(df_path, engine='pyarrow')
                        except ImportError:
                            logger.warning("PyArrow not available, cannot load parquet file")
                            df = None
                    elif df_path.endswith('.pkl'):
                        with open(df_path, 'rb') as f:
                            df = pickle.load(f)
                    if df is not None:
                        logger.info(f"Loaded dataframe checkpoint: {df_path}")
                except Exception as e:
                    logger.warning(f"Could not load dataframe checkpoint: {e}")
                    df = None
            
            state["dataframe"] = df
            logger.info(f"Pipeline state loaded: version_id={state.get('version_id')}")
            return state
            
        except Exception as e:
            logger.error(f"Error loading pipeline state: {e}", exc_info=True)
            return None
    
    def clear_state(self) -> bool:
        """Clear saved pipeline state
        
        Returns:
            True if successful, False otherwise
        """
        try:
            # Remove state file
            if self.state_file.exists():
                self.state_file.unlink()
            
            # Remove checkpoint directory contents
            if self.checkpoint_dir.exists():
                for file in self.checkpoint_dir.iterdir():
                    if file.is_file():
                        file.unlink()
            
            logger.info("Pipeline state cleared")
            return True
            
        except Exception as e:
            logger.error(f"Error clearing pipeline state: {e}", exc_info=True)
            return False
    
    def cleanup_old_checkpoints(self, keep_latest: int = 3):
        """Clean up old checkpoint files, keeping only the latest N
        
        Args:
            keep_latest: Number of latest checkpoints to keep
        """
        try:
            if not self.checkpoint_dir.exists():
                return
            
            # Get all checkpoint files sorted by modification time
            checkpoint_files = sorted(
                self.checkpoint_dir.glob("*_dataframe.*"),
                key=lambda p: p.stat().st_mtime,
                reverse=True
            )
            
            # Remove old checkpoints
            for old_file in checkpoint_files[keep_latest:]:
                try:
                    old_file.unlink()
                    logger.debug(f"Removed old checkpoint: {old_file}")
                except Exception as e:
                    logger.warning(f"Could not remove old checkpoint {old_file}: {e}")
            
        except Exception as e:
            logger.warning(f"Error cleaning up old checkpoints: {e}")
    
    def _clean_for_json(self, obj: Any) -> Any:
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
        elif isinstance(obj, pd.DataFrame):
            # Don't serialize DataFrame directly, it should be saved separately
            return {"_type": "DataFrame", "rows": len(obj), "columns": list(obj.columns)}
        elif isinstance(obj, pd.Series):
            return {"_type": "Series", "values": obj.tolist()}
        elif hasattr(obj, 'item'):  # numpy scalar
            return obj.item()
        else:
            return obj
    
    def _json_serializer(self, obj):
        """Custom JSON serializer for numpy types and other non-serializable objects"""
        if isinstance(obj, (np.integer, np.int64, np.int32, np.int16, np.int8)):
            return int(obj)
        elif isinstance(obj, (np.floating, np.float64, np.float32, np.float16)):
            return float(obj)
        elif isinstance(obj, np.ndarray):
            return obj.tolist()
        elif isinstance(obj, np.bool_):
            return bool(obj)
        elif isinstance(obj, (datetime,)):
            return obj.isoformat()
        elif hasattr(obj, '__dict__'):
            return obj.__dict__
        else:
            return str(obj)

