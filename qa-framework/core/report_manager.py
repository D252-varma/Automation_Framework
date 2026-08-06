import json
from pathlib import Path
from typing import Dict, Any
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("report_manager")

class ReportManager:
    """Manages metadata for test execution reports, environment properties, and summaries."""

    @staticmethod
    def generate_summary(results: Dict[str, Any], filepath: str = "reports/summary.json") -> Path:
        """Saves a JSON execution summary report."""
        dest_path = Path(filepath)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        
        try:
            logger.info(f"Writing execution summary to '{dest_path}'")
            with open(dest_path, "w", encoding="utf-8") as f:
                json.dump(results, f, indent=4)
            return dest_path
        except Exception as e:
            logger.error(f"Failed to generate summary report: {e}", exc_info=True)
            raise

    @staticmethod
    def update_environment_properties(properties: Dict[str, str], alluredir: str) -> None:
        """Writes properties to the allure environment file, reflecting the current run only.

        Uses "w" (not "a"): this runs once per pytest_sessionfinish, but when pytest is invoked
        directly (bypassing orchestrator.py's allure-results cleanup) across multiple runs
        against the same --alluredir, append-mode would keep duplicating every key on each run
        and corrupt Allure's environment widget.
        """
        dest_dir = Path(alluredir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        env_file = dest_dir / "environment.properties"

        try:
            logger.info(f"Updating Allure environment properties at '{env_file}'")
            with open(env_file, "w") as f:
                for k, v in properties.items():
                    f.write(f"{k}={v}\n")
        except Exception as e:
            logger.error(f"Failed to update environment properties: {e}", exc_info=True)
            raise
