import json
from pathlib import Path
from typing import Any, Dict, List

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("health_dashboard")


class HealthDashboard:
    """Framework Health Dashboard (changes2.md "Missing Enterprise Features"). Every runtime
    intelligence module in this framework already writes its own artifact — execution summaries,
    flaky-test history, locator success/failure stats, LLM call audit logs, network intelligence,
    open defects, Smart Rerun coverage, artifact version history, obsolete-artifact cleanup — but
    each only lives in its own file and nobody aggregates them into one place. This pulls all of
    it together into a single, read-only snapshot of framework health.

    Pure aggregation: reads existing artifacts, computes nothing new, and never fails the caller
    if a given source doesn't exist yet (a fresh checkout has none of these — that's a valid, if
    empty, health snapshot).
    """

    _root_dir = Path(__file__).parent.parent

    @staticmethod
    def _safe_json(path: Path, default: Any = None) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            logger.debug(f"Failed to parse {path}: {e}")
            return default

    @classmethod
    def _summarize_locator_stats(cls, stats: Dict[str, Any]) -> Dict[str, Any]:
        """Flags elements whose locators are failing more than they succeed — a leading
        indicator of drift before it shows up as a hard test failure."""
        struggling = []
        total_success = total_failure = 0
        for element_name, locators in (stats or {}).items():
            elem_success = elem_failure = 0
            for _, counts in locators.items():
                elem_success += counts.get("success", 0)
                elem_failure += counts.get("failure", 0)
            total_success += elem_success
            total_failure += elem_failure
            attempts = elem_success + elem_failure
            if attempts >= 2 and elem_failure > elem_success:
                struggling.append({
                    "element": element_name,
                    "success": elem_success,
                    "failure": elem_failure,
                })
        struggling.sort(key=lambda e: e["failure"], reverse=True)
        return {
            "elements_tracked": len(stats or {}),
            "total_success": total_success,
            "total_failure": total_failure,
            "struggling_elements": struggling[:10],
        }

    @classmethod
    def _summarize_llm_usage(cls, log_path: Path, tail_lines: int = 500) -> Dict[str, Any]:
        if not log_path.exists():
            return {"total_calls_seen": 0, "success": 0, "cache_hit": 0, "retry": 0, "failed": 0}
        counts = {"success": 0, "cache_hit": 0, "retry": 0, "failed": 0}
        total = 0
        try:
            lines = log_path.read_text(encoding="utf-8").splitlines()[-tail_lines:]
            for line in lines:
                try:
                    entry = json.loads(line)
                except Exception:
                    continue
                total += 1
                status = entry.get("status", "")
                if status in counts:
                    counts[status] += 1
        except Exception as e:
            logger.debug(f"Failed to parse LLM call log: {e}")
        return {"total_calls_seen": total, **counts}

    @classmethod
    def _summarize_sede_discovery(cls) -> Dict[str, Any]:
        """Scans element_repository/docs/*_discovery_meta.json sidecars (see
        utilities/auto_element_capturer.py's _write_discovery_meta) for how each feature's most
        recent element discovery was actually sourced."""
        docs_dir = cls._root_dir / "element_repository" / "docs"
        by_mode: Dict[str, int] = {}
        entries: List[Dict[str, Any]] = []
        if docs_dir.exists():
            for f in sorted(docs_dir.glob("*_discovery_meta.json")):
                meta = cls._safe_json(f, {})
                if not meta:
                    continue
                mode = meta.get("mode", "unknown")
                by_mode[mode] = by_mode.get(mode, 0) + 1
                entries.append({"page_name": meta.get("page_name"), "mode": mode, "timestamp": meta.get("timestamp")})
        return {"by_mode": by_mode, "features": entries}

    @classmethod
    def collect(cls) -> Dict[str, Any]:
        root = cls._root_dir

        exec_summary = cls._safe_json(root / "execution" / "execution_summary.json", {})
        flaky_report = cls._safe_json(root / "artifacts" / "flaky_tests_report.json", {})
        network_intel = cls._safe_json(root / "artifacts" / "network_intelligence" / "observed_api_endpoints.json", {})
        locator_stats = cls._safe_json(root / "execution" / "locator_stats.json", {})
        dependency_map = cls._safe_json(root / "execution" / "test_dependency_map.json", {})
        obsolete_manifest = cls._safe_json(root / "artifacts" / "_obsolete" / "manifest.json", [])

        defects_dir = root / "artifacts" / "defects" / "open"
        open_defects = len(list(defects_dir.glob("DF_*"))) if defects_dir.exists() else 0

        versions_root = root / "artifacts" / "_versions"
        versioned_artifacts = len(list(versions_root.iterdir())) if versions_root.exists() else 0

        return {
            "last_execution": exec_summary.get("metrics", {}),
            "slowest_tests": exec_summary.get("slowest_tests", []),
            "flaky_tests": {
                "this_session": exec_summary.get("metrics", {}).get("flaky_tests_count", 0),
                "historical_total_tracked": flaky_report.get("total_tests_tracked", 0),
                "historically_flaky": flaky_report.get("flaky_tests", []),
            },
            "locator_health": cls._summarize_locator_stats(locator_stats),
            "llm_usage": cls._summarize_llm_usage(root / "logs" / "preparation" / "llm_calls.log"),
            "network_intelligence": {"distinct_endpoints_observed": len(network_intel.get("endpoints", []))},
            "sede_discovery": cls._summarize_sede_discovery(),
            "smart_rerun": {"tests_with_dependency_footprint": len(dependency_map)},
            "versioned_artifacts": {"artifacts_with_history": versioned_artifacts},
            "obsolete_cleanup": {"archived_total": len(obsolete_manifest)},
            "open_defects": open_defects,
        }

    @classmethod
    def _to_markdown(cls, health: Dict[str, Any]) -> str:
        m = health["last_execution"]
        lines = [
            "# Framework Health Dashboard",
            "",
            "Aggregated snapshot of the framework's own runtime intelligence artifacts. Regenerate "
            "any time — this reads existing data, it doesn't run anything.",
            "",
            "## Last Test Execution",
            f"- Total: {m.get('total', 0)} | Passed: {m.get('passed', 0)} | Failed: {m.get('failed', 0)} | "
            f"Skipped: {m.get('skipped', 0)} | Defect density: {m.get('defect_density', 'N/A')}",
            "",
            "## Flaky Tests",
            f"- This session: {health['flaky_tests']['this_session']} | "
            f"Tracked historically: {health['flaky_tests']['historical_total_tracked']} | "
            f"Currently flaky: {len(health['flaky_tests']['historically_flaky'])}",
            "",
            "## Locator Health",
            f"- Elements tracked: {health['locator_health']['elements_tracked']} | "
            f"Success: {health['locator_health']['total_success']} | Failure: {health['locator_health']['total_failure']}",
        ]
        struggling = health["locator_health"]["struggling_elements"]
        if struggling:
            lines.append("- ⚠️ Struggling elements (more failures than successes):")
            for s in struggling:
                lines.append(f"  - `{s['element']}`: {s['success']}✓ / {s['failure']}✗")
        lines += [
            "",
            "## LLM Usage (recent)",
            f"- Calls seen: {health['llm_usage']['total_calls_seen']} | Success: {health['llm_usage']['success']} | "
            f"Cache hits: {health['llm_usage']['cache_hit']} | Retries: {health['llm_usage']['retry']} | "
            f"Failed: {health['llm_usage']['failed']}",
            "",
            "## Network Intelligence",
            f"- Distinct endpoints observed: {health['network_intelligence']['distinct_endpoints_observed']}",
            "",
            "## SEDE Discovery Provenance",
            f"- By mode: {health['sede_discovery']['by_mode'] or 'no discovery runs recorded yet'}",
            "",
            "## Smart Rerun",
            f"- Tests with a recorded dependency footprint: {health['smart_rerun']['tests_with_dependency_footprint']}",
            "",
            "## Versioned Artifacts",
            f"- Artifacts with version history: {health['versioned_artifacts']['artifacts_with_history']}",
            "",
            "## Obsolete Artifact Cleanup",
            f"- Archived to date: {health['obsolete_cleanup']['archived_total']}",
            "",
            "## Defects",
            f"- Open defects: {health['open_defects']}",
        ]
        return "\n".join(lines)

    @classmethod
    def write_artifacts(cls, dest_dir: Path = None) -> List[str]:
        dest_dir = dest_dir or (cls._root_dir / "artifacts")
        dest_dir.mkdir(parents=True, exist_ok=True)

        health = cls.collect()
        json_path = dest_dir / "framework_health_dashboard.json"
        json_path.write_text(json.dumps(health, indent=2), encoding="utf-8")

        md_path = dest_dir / "framework_health_dashboard.md"
        md_path.write_text(cls._to_markdown(health), encoding="utf-8")

        root_resolved = cls._root_dir.resolve()
        try:
            return [
                str(json_path.resolve().relative_to(root_resolved)),
                str(md_path.resolve().relative_to(root_resolved)),
            ]
        except ValueError:
            return [str(json_path.resolve()), str(md_path.resolve())]
