import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Set

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("obsolete_artifact_cleaner")


class ObsoleteArtifactCleaner:
    """Automatic cleanup of obsolete generated files (changes2.md "Missing Enterprise
    Features"). Every feature run through `orchestrator.py prepare` leaves generated page
    objects, element repositories, test scripts, and test data on disk under fixed naming
    conventions — but nothing ever removes them if a feature is renamed, abandoned, or
    superseded, so the generated tree only ever grows.

    A file is a cleanup *candidate* only if ALL of the following hold:
      1. It matches a pipeline-owned naming convention AND has a matching counterpart under
         artifacts/ui/... — every prep stage dual-writes its output to both a "legacy" path
         (pages/, tests/ui/, element_repository/) and an artifacts/ui/... copy, so a missing
         artifacts/ counterpart means the file was never actually pipeline-generated (e.g. hand
         authored) and must never be touched by this tool.
      2. Its derived feature name has no matching requirement_analysis_*.md or
         business_flow_*.md for the CURRENTLY ACTIVE site — i.e. the pipeline has no current
         record of that feature. A doc that exists but was written for a different, since-
         abandoned site (its content never mentions the active site's domain) counts the same
         as no record at all — this is what catches artifacts left over from a prior
         `orchestrator.py prepare` run against a different target site (Gap 12, pain-point.md).
      3. It is not currently referenced in Smart Rerun's dependency map (core/impact_analyzer.py)
         — i.e. no recorded test actually depends on it.

    Deliberately excluded from consideration entirely (not just protected by name):
      - pages/*_custom.py and pages/*_page.py: Page Object Generation only ever writes these
        `if not path.exists()` (see orchestrator.py's run_stage_11) specifically so a human can
        hand-customize them and have that survive every future regeneration. Auto-archiving them
        would defeat that design outright.
      - Anything not matching the artifacts/ui/... dual-write pattern, e.g. pages/base_page.py —
        core framework infrastructure, not a generated artifact, even though its filename happens
        to match the `*_page.py` glob.

    Never deletes: candidates are moved to artifacts/_obsolete/<original relative path>,
    preserving structure, with a manifest recording what moved and when — fully reversible.
    """

    _root_dir = Path(__file__).parent.parent
    _archive_dir = _root_dir / "artifacts" / "_obsolete"

    _PROTECTED_BASENAMES = {"movie_booking.json", "movie_ticket_booking.json", "base_page.py"}

    # (directory relative to framework root, glob pattern, required artifacts/ counterpart dir)
    # Only *_generated.py is included for pages/ — see class docstring on why _custom.py/_page.py
    # are excluded entirely rather than just name-protected.
    _GENERATED_GLOBS = [
        ("pages", "*_generated.py", "artifacts/ui/page_objects"),
        ("element_repository", "*.json", "artifacts/ui/element_repository"),
        ("tests/ui", "test_*.py", "artifacts/ui/test_scripts"),
    ]
    # test_data/ has no artifacts/ui/ counterpart (Stage 13 only ever writes here directly), but
    # the naming convention is exclusively pipeline-owned — no hand-authored equivalent exists
    # anywhere else in the codebase — so it's still safe to scan on the known-feature check alone.
    _TEST_DATA_GLOB = ("test_data", "test_data_*.json")

    @classmethod
    def _current_site_domain(cls) -> str:
        """Bare domain (no scheme, no 'www.') of the currently active site's base_url, or ''
        if unavailable — used to tell a feature's analysis doc apart from one written for a
        previously-active, now-abandoned site (Gap 12, pain-point.md)."""
        try:
            from core.config_manager import ConfigManager
            from urllib.parse import urlparse
            base_url = ConfigManager.get("base_url", "") or ""
            netloc = urlparse(base_url if "://" in base_url else f"https://{base_url}").netloc.lower()
            return netloc[4:] if netloc.startswith("www.") else netloc
        except Exception:
            return ""

    @classmethod
    def _known_features(cls) -> Set[str]:
        features: Set[str] = set()
        current_domain = cls._current_site_domain()
        sources = [
            (cls._root_dir / "artifacts/ui/requirement_analysis", "requirement_analysis_"),
            (cls._root_dir / "artifacts/ui/business_flow", "business_flow_"),
        ]
        for dir_path, prefix in sources:
            if not dir_path.exists():
                continue
            for f in dir_path.glob(f"{prefix}*.md"):
                if not f.stem.startswith(prefix):
                    continue
                feature = f.stem[len(prefix):]
                if current_domain:
                    try:
                        content = f.read_text(encoding="utf-8", errors="ignore").lower()
                        if current_domain not in content:
                            # Analysis doc exists but was written for a different site -- treat
                            # this feature as unknown, same as if no doc existed at all.
                            continue
                    except Exception:
                        pass
                features.add(feature)
        return features

    @classmethod
    def _referenced_paths(cls) -> Set[str]:
        try:
            from core.impact_analyzer import ImpactAnalyzer
            dep_map = ImpactAnalyzer.load_dependency_map()
        except Exception as e:
            logger.debug(f"Could not load Smart Rerun dependency map (treating as empty): {e}")
            return set()
        referenced: Set[str] = set()
        for entry in dep_map.values():
            script = entry.get("script")
            if script:
                referenced.add(script)
            referenced.update(entry.get("dependency_files", []) or [])
        return referenced

    @classmethod
    def _feature_from_file(cls, path: Path, dir_name: str) -> str:
        stem = path.stem
        if dir_name == "pages" and stem.endswith("_generated"):
            return stem[: -len("_generated")]
        if dir_name == "tests/ui" and stem.startswith("test_"):
            return stem[len("test_"):]
        if dir_name == "test_data" and stem.startswith("test_data_"):
            return stem[len("test_data_"):]
        if dir_name == "element_repository" and stem.endswith("_discovery_meta"):
            # SEDE's sidecar provenance file (core/auto_element_capturer.py::_write_discovery_meta)
            # belongs to the same feature as the real repository — without this, the meta file's
            # own feature_guess never matches known_features and it gets flagged as obsolete even
            # when the feature it documents is the current, active one.
            return stem[: -len("_discovery_meta")]
        return stem  # element_repository/*.json — filename itself is the feature name

    @classmethod
    def _scan_one(cls, dir_name: str, f: Path, known_features: Set[str], referenced: Set[str]) -> Dict[str, Any]:
        rel = str(f.relative_to(cls._root_dir))
        if f.name in cls._PROTECTED_BASENAMES or rel in referenced:
            return None
        feature_guess = cls._feature_from_file(f, dir_name)
        if feature_guess in known_features:
            return None
        return {"path": rel, "feature_guess": feature_guess, "size_bytes": f.stat().st_size}

    @classmethod
    def scan(cls) -> List[Dict[str, Any]]:
        """Returns cleanup candidates without touching the filesystem."""
        known_features = cls._known_features()
        referenced = cls._referenced_paths()
        candidates = []

        for dir_name, glob_pattern, counterpart_dir in cls._GENERATED_GLOBS:
            dir_path = cls._root_dir / dir_name
            if not dir_path.exists():
                continue
            for f in sorted(dir_path.glob(glob_pattern)):
                # Requires a matching artifacts/ui/... counterpart — see class docstring.
                if not (cls._root_dir / counterpart_dir / f.name).exists():
                    continue
                candidate = cls._scan_one(dir_name, f, known_features, referenced)
                if candidate:
                    candidates.append(candidate)

        test_data_dir_name, test_data_glob = cls._TEST_DATA_GLOB
        test_data_dir = cls._root_dir / test_data_dir_name
        if test_data_dir.exists():
            for f in sorted(test_data_dir.glob(test_data_glob)):
                candidate = cls._scan_one(test_data_dir_name, f, known_features, referenced)
                if candidate:
                    candidates.append(candidate)

        return candidates

    @classmethod
    def archive(cls, candidates: List[Dict[str, Any]] = None) -> List[str]:
        """Moves scan() candidates (or a caller-supplied subset) into artifacts/_obsolete/,
        preserving their original relative path. Returns the list of paths actually archived."""
        if candidates is None:
            candidates = cls.scan()

        cls._archive_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = cls._archive_dir / "manifest.json"
        manifest = []
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if not isinstance(manifest, list):
                    manifest = []
            except Exception:
                manifest = []

        archived: List[str] = []
        for c in candidates:
            src = cls._root_dir / c["path"]
            if not src.exists():
                continue
            dest = cls._archive_dir / c["path"]
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(src), str(dest))
            except Exception as e:
                logger.warning(f"Failed to archive '{c['path']}': {e}")
                continue
            manifest.append({
                "original_path": c["path"],
                "archived_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "feature_guess": c.get("feature_guess", ""),
            })
            archived.append(c["path"])
            logger.info(f"Archived obsolete artifact: '{c['path']}' -> artifacts/_obsolete/{c['path']}")

        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return archived

    @classmethod
    def restore(cls, original_path: str) -> bool:
        """Moves a previously archived file back to its original location."""
        archived_path = cls._archive_dir / original_path
        dest = cls._root_dir / original_path
        if not archived_path.exists():
            logger.warning(f"No archived file found for '{original_path}'")
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(archived_path), str(dest))
            return True
        except Exception as e:
            logger.warning(f"Failed to restore '{original_path}': {e}")
            return False
