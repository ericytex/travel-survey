"""
Versioning system for pipeline outputs
"""
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, Optional, List, Any
import hashlib
import numpy as np

class VersionManager:
    """Manages versioning and tracking of pipeline runs"""
    
    def __init__(self, metadata_dir: Path):
        self.metadata_dir = metadata_dir
        self.metadata_dir.mkdir(exist_ok=True)
        self.version_file = metadata_dir / "versions.json"
        self.versions = self._load_versions()
    
    def _load_versions(self) -> List[Dict]:
        """Load version history"""
        if self.version_file.exists():
            try:
                with open(self.version_file, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, ValueError) as e:
                # If JSON is corrupted, backup and start fresh
                import shutil
                backup_file = self.version_file.with_suffix('.json.backup')
                shutil.copy2(self.version_file, backup_file)
                return []
        return []
    
    def _save_versions(self):
        """Save version history"""
        # Clean versions before saving
        cleaned_versions = [self._clean_for_json(v) for v in self.versions]
        with open(self.version_file, 'w') as f:
            json.dump(cleaned_versions, f, indent=2, default=self._json_serializer)
    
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
    
    def create_version(self, input_file: Path, run_id: str) -> Dict:
        """Create a new version entry"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        version_id = f"v{timestamp}_{run_id[:8]}"
        
        # Calculate file hash for tracking
        file_hash = self._calculate_file_hash(input_file) if input_file.exists() else None
        
        version_info = {
            "version_id": version_id,
            "timestamp": timestamp,
            "run_id": run_id,
            "input_file": str(input_file),
            "input_file_hash": file_hash,
            "status": "running",
            "stages": {},
            "output_file": None,
            "previous_version": self.get_latest_version_id(),
            "metadata": {}
        }
        
        self.versions.append(version_info)
        self._save_versions()
        return version_info
    
    def update_version(self, version_id: str, updates: Dict):
        """Update version information"""
        version = self.get_version(version_id)
        if version:
            # Convert numpy types to native Python types before updating
            cleaned_updates = self._clean_for_json(updates)
            version.update(cleaned_updates)
            self._save_versions()
    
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
        elif isinstance(obj, (datetime,)):
            return obj.isoformat()
        elif hasattr(obj, 'item'):  # numpy scalar
            return obj.item()
        else:
            return obj
    
    def get_version(self, version_id: str) -> Optional[Dict]:
        """Get version by ID"""
        for v in self.versions:
            if v["version_id"] == version_id:
                return v
        return None
    
    def get_latest_version_id(self) -> Optional[str]:
        """Get latest version ID"""
        if self.versions:
            return self.versions[-1]["version_id"]
        return None
    
    def get_latest_version(self) -> Optional[Dict]:
        """Get latest version"""
        if self.versions:
            return self.versions[-1]
        return None
    
    def _calculate_file_hash(self, file_path: Path) -> str:
        """Calculate SHA256 hash of file"""
        sha256_hash = hashlib.sha256()
        with open(file_path, "rb") as f:
            for byte_block in iter(lambda: f.read(4096), b""):
                sha256_hash.update(byte_block)
        return sha256_hash.hexdigest()
    
    def get_version_history(self, limit: int = 10) -> List[Dict]:
        """Get version history (most recent first)"""
        return list(reversed(self.versions[-limit:]))
    
    def cleanup_old_versions(self, keep_count: int = 10):
        """Remove old version entries (keeps metadata, not files)"""
        if len(self.versions) > keep_count:
            self.versions = self.versions[-keep_count:]
            self._save_versions()

