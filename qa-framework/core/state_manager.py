import os
import json
import hashlib
import datetime
from pathlib import Path
from typing import Dict, Any, List

class PipelineStateManager:
    """
    Manages persistence and verification of stages in the AI-Orchestrated preparation pipeline.
    Tracks state inside qa-framework/.state/ directory.
    """
    def __init__(self, state_dir: Path = None):
        if state_dir is None:
            self.state_dir = Path(__file__).parent.parent / ".state"
        else:
            self.state_dir = Path(state_dir)
        self.state_dir.mkdir(exist_ok=True, parents=True)

    def _get_file_path(self, stage_name: str) -> Path:
        # Standardize stage name to lowercase with underscores
        filename = stage_name.lower().replace(" ", "_").replace("/", "_") + ".json"
        return self.state_dir / filename

    def get_stage_state(self, stage_name: str) -> Dict[str, Any]:
        """Loads the current state of a stage. Returns default state if not exists."""
        file_path = self._get_file_path(stage_name)
        if file_path.exists():
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        
        return {
            "stage_name": stage_name,
            "status": "Pending",
            "start_time": None,
            "end_time": None,
            "generated_artifacts": [],
            "hitl_decision": None,
            "retry_count": 0,
            "inputs_checksum": None
        }

    def save_stage_state(self, stage_name: str, state: Dict[str, Any]) -> None:
        """Saves/Updates the state of a stage to the filesystem."""
        file_path = self._get_file_path(stage_name)
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=4)

    def calculate_checksum(self, *inputs: Any) -> str:
        """Calculates a stable MD5 checksum of inputs to detect if they have changed."""
        hasher = hashlib.md5()
        for item in inputs:
            if isinstance(item, (dict, list)):
                serialized = json.dumps(item, sort_keys=True)
            else:
                serialized = str(item)
            hasher.update(serialized.encode("utf-8"))
        return hasher.hexdigest()

    def clear_all_states(self) -> None:
        """Clears all persisted state files to reset the pipeline."""
        for path in self.state_dir.glob("*.json"):
            try:
                path.unlink()
            except Exception:
                pass

    def clear_states_for_suite(self, stage_names: List[str]) -> None:
        """Clears persisted state for a specific suite's stage list."""
        for stage_name in stage_names:
            file_path = self._get_file_path(stage_name)
            if file_path.exists():
                try:
                    file_path.unlink()
                except Exception:
                    pass

    def get_completed_stages(self) -> List[str]:
        """Returns stage names marked Completed or Approved."""
        completed = []
        for path in sorted(self.state_dir.glob("*.json")):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if data.get("status") in ("Completed", "Approved"):
                    completed.append(data.get("stage_name", path.stem))
            except Exception:
                continue
        return completed

    def should_skip_stage(self, stage_name: str, from_stage: str = None, stage_order: List[str] = None) -> bool:
        """Returns True when resuming and this stage precedes the requested start stage."""
        if not from_stage or not stage_order:
            return False
        try:
            return stage_order.index(stage_name) < stage_order.index(from_stage)
        except ValueError:
            return False

    def is_stage_approved(self, stage_name: str, checksum: str = None) -> bool:
        """Checks if a stage was previously approved with matching input checksum."""
        state = self.get_stage_state(stage_name)
        if state.get("hitl_decision") == "Approve" or state.get("status") == "Approved":
            if checksum is None or state.get("inputs_checksum") == checksum:
                return True
        return False

