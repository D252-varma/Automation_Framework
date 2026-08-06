import os
import shutil
from pathlib import Path
from typing import List, Dict, Tuple
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("artifact_consistency")

class ArtifactConsistencyValidator:
    """
    Validates and synchronizes dual-written framework artifacts.
    Primary storage: `artifacts/ui/...`
    Legacy storage: `pages/`, `element_repository/`, `tests/ui/`
    
    Ensures that primary generated artifacts stay 100% synchronized with legacy mirror paths,
    detecting drift and auto-healing out-of-sync files.
    """

    PAIRED_DIRECTORIES: List[Tuple[str, str]] = [
        ("artifacts/ui/element_repository", "element_repository"),
        ("artifacts/ui/page_objects", "pages"),
        ("artifacts/ui/test_scripts", "tests/ui"),
    ]

    @classmethod
    def check_consistency(cls) -> Dict[str, List[str]]:
        """
        Checks for drift between primary artifacts and legacy mirror directories.
        Returns a dictionary summarizing missing or out-of-sync files.
        """
        root_dir = Path(__file__).parent.parent
        results = {
            "missing_in_legacy": [],
            "missing_in_primary": [],
            "out_of_sync": [],
        }

        for primary_rel, legacy_rel in cls.PAIRED_DIRECTORIES:
            primary_dir = root_dir / primary_rel
            legacy_dir = root_dir / legacy_rel

            if not primary_dir.exists():
                continue

            for primary_file in primary_dir.glob("*"):
                if primary_file.is_file() and not primary_file.name.startswith("."):
                    legacy_file = legacy_dir / primary_file.name
                    if not legacy_file.exists():
                        results["missing_in_legacy"].append(str(legacy_file.relative_to(root_dir)))
                    else:
                        if primary_file.read_bytes() != legacy_file.read_bytes():
                            results["out_of_sync"].append(str(primary_file.relative_to(root_dir)))

        return results

    @classmethod
    def sync_all(cls, prefer_primary: bool = True) -> int:
        """
        Synchronizes all paired artifact directories.
        If prefer_primary is True, overwrites legacy files with primary artifacts.
        Returns the number of files updated/synchronized.
        """
        root_dir = Path(__file__).parent.parent
        sync_count = 0

        for primary_rel, legacy_rel in cls.PAIRED_DIRECTORIES:
            primary_dir = root_dir / primary_rel
            legacy_dir = root_dir / legacy_rel

            if not primary_dir.exists():
                continue

            legacy_dir.mkdir(parents=True, exist_ok=True)

            for primary_file in primary_dir.glob("*"):
                if primary_file.is_file() and not primary_file.name.startswith("."):
                    legacy_file = legacy_dir / primary_file.name
                    if not legacy_file.exists() or (legacy_file.read_bytes() != primary_file.read_bytes()):
                        shutil.copy2(primary_file, legacy_file)
                        logger.info(f"[Artifact Consistency] Auto-synced '{primary_file.name}' -> '{legacy_rel}/'")
                        sync_count += 1

        if sync_count > 0:
            logger.info(f"[Artifact Consistency] Total synchronized files: {sync_count}")
        return sync_count
