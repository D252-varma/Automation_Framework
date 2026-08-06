import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Set

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("impact_analyzer")


class ImpactAnalyzer:
    """Smart Rerun (changes2.md "Missing Enterprise Features": "Smart rerun (only impacted
    tests)"). Tracks which files each test actually depends on — its page-object modules and
    the element_repository locator files they load — so that after a change to a single
    page/locator, only the tests whose recorded footprint touches a changed file need to run,
    instead of the whole suite.

    Two files persist this across runs, both under execution/ alongside the framework's other
    replay/history artifacts:
      - test_dependency_map.json: {test_nodeid: {"script": rel_path, "dependency_files": [...]}}
      - dependency_hashes.json:   {rel_path: sha256} — content hash as of the last completed run

    Safe-by-default: a test with no recorded footprint (never run before, or footprint history
    lost) is always treated as impacted rather than silently skipped.
    """

    _root_dir = Path(__file__).parent.parent
    _dep_map_path = _root_dir / "execution" / "test_dependency_map.json"
    _hash_manifest_path = _root_dir / "execution" / "dependency_hashes.json"

    # ---- persistence ----------------------------------------------------

    @classmethod
    def load_dependency_map(cls) -> Dict[str, Dict[str, Any]]:
        if not cls._dep_map_path.exists():
            return {}
        try:
            with open(cls._dep_map_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            logger.warning(f"Failed to load dependency map: {e}")
            return {}

    @classmethod
    def save_dependency_map(cls, dep_map: Dict[str, Dict[str, Any]]) -> None:
        cls._dep_map_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(cls._dep_map_path, "w", encoding="utf-8") as f:
                json.dump(dep_map, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save dependency map: {e}")

    @classmethod
    def merge_dependency_map(cls, session_entries: Dict[str, Dict[str, Any]]) -> None:
        """Merges this session's freshly-recorded footprints into the persisted map, preserving
        footprint history for any test that simply wasn't collected/run this session (e.g. an
        --impacted-only or --indices run) rather than overwriting the whole file."""
        if not session_entries:
            return
        dep_map = cls.load_dependency_map()
        dep_map.update(session_entries)
        cls.save_dependency_map(dep_map)

    @classmethod
    def load_hash_manifest(cls) -> Dict[str, str]:
        if not cls._hash_manifest_path.exists():
            return {}
        try:
            with open(cls._hash_manifest_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            logger.warning(f"Failed to load dependency hash manifest: {e}")
            return {}

    @classmethod
    def save_hash_manifest(cls, manifest: Dict[str, str]) -> None:
        cls._hash_manifest_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(cls._hash_manifest_path, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save dependency hash manifest: {e}")

    # ---- hashing ----------------------------------------------------------

    @classmethod
    def _hash_file(cls, rel_path: str) -> str:
        abs_path = cls._root_dir / rel_path
        try:
            return hashlib.sha256(abs_path.read_bytes()).hexdigest()
        except Exception:
            return ""

    @classmethod
    def _tracked_files(cls, dep_map: Dict[str, Dict[str, Any]]) -> Set[str]:
        tracked: Set[str] = set()
        for entry in dep_map.values():
            script = entry.get("script")
            if script:
                tracked.add(script)
            tracked.update(entry.get("dependency_files", []) or [])
        return tracked

    # ---- impact computation ------------------------------------------------

    @classmethod
    def compute_impacted_tests(cls) -> Dict[str, Any]:
        """Returns:
          {
            "has_baseline": bool,          # False on the very first run (no history yet)
            "known_tests": set(nodeid),    # tests we have footprint history for
            "impacted_tests": set(nodeid), # subset of known_tests whose footprint changed
            "changed_files": [rel_path...],
            "reason": str,
          }
        A test not in known_tests should always be run (safe default) — the caller is only meant
        to deselect tests that are IN known_tests but NOT in impacted_tests.
        """
        dep_map = cls.load_dependency_map()
        if not dep_map:
            return {
                "has_baseline": False,
                "known_tests": set(),
                "impacted_tests": set(),
                "changed_files": [],
                "reason": "No dependency history yet — running the full suite to build a baseline.",
            }

        old_hashes = cls.load_hash_manifest()
        tracked_files = cls._tracked_files(dep_map)

        changed_files = set()
        for rel_path in tracked_files:
            current_hash = cls._hash_file(rel_path)
            if current_hash != old_hashes.get(rel_path, ""):
                changed_files.add(rel_path)

        known_tests = set(dep_map.keys())
        impacted_tests = set()
        for nodeid, entry in dep_map.items():
            footprint = set(entry.get("dependency_files", []) or [])
            script = entry.get("script")
            if script:
                footprint.add(script)
            if footprint & changed_files:
                impacted_tests.add(nodeid)

        return {
            "has_baseline": True,
            "known_tests": known_tests,
            "impacted_tests": impacted_tests,
            "changed_files": sorted(changed_files),
            "reason": f"{len(changed_files)} changed file(s) detected against the last recorded baseline.",
        }

    @classmethod
    def refresh_baseline(cls) -> None:
        """Rehashes every file currently referenced in the dependency map. Call once per session
        after tests have run (and after merge_dependency_map), so the next --impacted-only
        comparison is measured against up-to-date content instead of drifting stale."""
        dep_map = cls.load_dependency_map()
        tracked_files = cls._tracked_files(dep_map)
        manifest = {}
        for rel_path in tracked_files:
            digest = cls._hash_file(rel_path)
            if digest:
                manifest[rel_path] = digest
        cls.save_hash_manifest(manifest)
