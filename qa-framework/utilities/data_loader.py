import json
import yaml
from typing import Any
from pathlib import Path
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("data_loader")

class DataLoader:
    """Utility class to read and parse external test data files (JSON, YAML)."""

    @staticmethod
    def _get_absolute_path(relative_path: str) -> Path:
        """Resolves target relative path under the test_data folder."""
        # Ensure we look in the project's test_data directory
        base_dir = Path(__file__).parent.parent / "test_data"
        return base_dir / relative_path

    @classmethod
    def load_json(cls, relative_path: str) -> Any:
        """Loads and returns parsed content from a JSON data file."""
        abs_path = cls._get_absolute_path(relative_path)
        logger.info(f"Loading JSON test data from: '{abs_path}'")
        
        if not abs_path.exists():
            err_msg = f"JSON test data file not found at: '{abs_path}'"
            logger.error(err_msg)
            raise FileNotFoundError(err_msg)
            
        try:
            with open(abs_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Failed to parse JSON file '{abs_path.name}': {e}", exc_info=True)
            raise

    @classmethod
    def load_yaml(cls, relative_path: str) -> Any:
        """Loads and returns parsed content from a YAML data file."""
        abs_path = cls._get_absolute_path(relative_path)
        logger.info(f"Loading YAML test data from: '{abs_path}'")
        
        if not abs_path.exists():
            err_msg = f"YAML test data file not found at: '{abs_path}'"
            logger.error(err_msg)
            raise FileNotFoundError(err_msg)
            
        try:
            with open(abs_path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            logger.error(f"Failed to parse YAML file '{abs_path.name}': {e}", exc_info=True)
            raise

    @classmethod
    def load_excel(cls, relative_path: str) -> Any:
        """Loads and returns parsed content from an Excel (.xlsx) data file as a list of dicts."""
        abs_path = cls._get_absolute_path(relative_path)
        logger.info(f"Loading Excel test data from: '{abs_path}'")
        
        if not abs_path.exists():
            err_msg = f"Excel test data file not found at: '{abs_path}'"
            logger.error(err_msg)
            raise FileNotFoundError(err_msg)
            
        try:
            import openpyxl
            wb = openpyxl.load_workbook(abs_path, data_only=True)
            sheet = wb.active
            rows = list(sheet.iter_rows(values_only=True))
            if not rows:
                return []
                
            headers = rows[0]
            data = []
            for row in rows[1:]:
                row_dict = {}
                for idx, cell_value in enumerate(row):
                    if idx < len(headers) and headers[idx] is not None:
                        row_dict[headers[idx]] = cell_value
                data.append(row_dict)
            return data
        except Exception as e:
            logger.error(f"Failed to parse Excel file '{abs_path.name}': {e}", exc_info=True)
            raise
