import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("artifact_versioning")


class ArtifactVersioning:
    """Versioned Artifacts (changes2.md "Missing Enterprise Features"). Generated artifacts
    (element repositories, page objects, test scripts) are currently overwritten in place on
    every regeneration — a regression introduced by a bad prompt or a flaky LLM response
    silently replaces a working artifact with no way to see what changed or roll back.

    Call `snapshot_before_write(path)` immediately before overwriting a generated artifact. It
    copies the file's current on-disk content into `artifacts/_versions/<key>/` with a
    timestamp + content hash, and records it in that artifact's manifest.json. A no-op the first
    time an artifact is created (nothing to snapshot yet).
    """

    _root_dir = Path(__file__).parent.parent
    _versions_root = _root_dir / "artifacts" / "_versions"

    @classmethod
    def _key_for(cls, target_path: Path) -> str:
        """Filesystem-safe identifier for an artifact, derived from its path relative to the
        framework root so the same logical artifact always maps to the same version directory
        regardless of which stage wrote it."""
        try:
            rel = target_path.resolve().relative_to(cls._root_dir.resolve())
        except ValueError:
            rel = target_path.name
        return str(rel).replace("/", "__").replace("\\", "__")

    @classmethod
    def snapshot_before_write(cls, target_path: Path) -> Optional[Path]:
        """Archives target_path's CURRENT content before the caller overwrites it. Returns the
        archived file's path, or None if there was nothing to snapshot (file didn't exist yet) or
        the snapshot failed (never blocks the caller's actual write — versioning is best-effort)."""
        target_path = Path(target_path)
        if not target_path.exists():
            return None
        try:
            content = target_path.read_bytes()
            content_hash = hashlib.sha256(content).hexdigest()[:12]

            version_dir = cls._versions_root / cls._key_for(target_path)
            version_dir.mkdir(parents=True, exist_ok=True)

            manifest_path = version_dir / "manifest.json"
            manifest = cls._load_manifest(manifest_path)

            # Don't archive the exact same content twice in a row (e.g. a stage that re-runs
            # without the artifact actually changing) — check against the most recent entry.
            if manifest and manifest[-1].get("hash") == content_hash:
                return None

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S%f")
            archived_name = f"{timestamp}_{content_hash}{target_path.suffix}"
            archived_path = version_dir / archived_name
            shutil.copy2(target_path, archived_path)

            manifest.append({
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "hash": content_hash,
                "archived_file": archived_name,
                "size_bytes": len(content),
            })
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            logger.info(f"Archived previous version of '{target_path}' -> {archived_path}")
            return archived_path
        except Exception as e:
            logger.warning(f"Failed to snapshot '{target_path}' before overwrite: {e}")
            return None

    @classmethod
    def _load_manifest(cls, manifest_path: Path) -> List[Dict[str, Any]]:
        if not manifest_path.exists():
            return []
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    @classmethod
    def list_versions(cls, target_path: Path) -> List[Dict[str, Any]]:
        """Returns this artifact's version history, oldest first."""
        version_dir = cls._versions_root / cls._key_for(Path(target_path))
        return cls._load_manifest(version_dir / "manifest.json")

    @classmethod
    def restore_version(cls, target_path: Path, archived_file: str) -> bool:
        """Overwrites target_path with a previously archived version (by its `archived_file`
        name from list_versions()). The current content is itself snapshotted first, so restoring
        is non-destructive to whatever was in place."""
        target_path = Path(target_path)
        version_dir = cls._versions_root / cls._key_for(target_path)
        archived_path = version_dir / archived_file
        if not archived_path.exists():
            logger.warning(f"No such archived version '{archived_file}' for '{target_path}'")
            return False
        cls.snapshot_before_write(target_path)
        try:
            shutil.copy2(archived_path, target_path)
            logger.info(f"Restored '{target_path}' from archived version '{archived_file}'")
            return True
        except Exception as e:
            logger.warning(f"Failed to restore '{target_path}' from '{archived_file}': {e}")
            return False
