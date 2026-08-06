import json
import time
from pathlib import Path
from typing import Any, Dict, List

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("flaky_test_detector")


class FlakyTestDetector:
    """
    Tracks each test's pass/fail outcome across runs (not just within one pytest session) and
    flags tests whose result is inconsistent across recent runs — the actual signature of flake,
    as distinct from a test that's simply always broken (a straightforward defect) or always
    green. A single session's pytest-rerun count alone can't tell these apart: a test that fails
    every run isn't flaky, it's broken; a test that fails once every ten runs is flaky even if it
    never triggered an in-session rerun.
    """

    _history_path = Path(__file__).parent.parent / "execution" / "test_history.json"
    HISTORY_WINDOW = 20  # keep last N recorded outcomes per test

    @classmethod
    def _load_history(cls) -> Dict[str, List[Dict[str, Any]]]:
        if not cls._history_path.exists():
            return {}
        try:
            with open(cls._history_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        except Exception as e:
            logger.warning(f"Failed to load test history, starting fresh: {e}")
            return {}

    @classmethod
    def _save_history(cls, history: Dict[str, List[Dict[str, Any]]]) -> None:
        cls._history_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(cls._history_path, "w", encoding="utf-8") as f:
                json.dump(history, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to save test history: {e}")

    @classmethod
    def record_session_results(
        cls,
        passed: List[str],
        failed: List[str],
        skipped: List[str],
        reruns: Dict[str, int] = None,
    ) -> Dict[str, Any]:
        """Appends this session's per-test outcomes to persisted history and returns a flaky-test
        analysis covering all history recorded so far (not just this session)."""
        reruns = reruns or {}
        history = cls._load_history()
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")

        def record(nodeid: str, status: str) -> None:
            entries = history.setdefault(nodeid, [])
            entries.append({"timestamp": timestamp, "status": status, "reruns": reruns.get(nodeid, 0)})
            history[nodeid] = entries[-cls.HISTORY_WINDOW:]

        for nodeid in passed:
            record(nodeid, "passed")
        for nodeid in failed:
            record(nodeid, "failed")
        for nodeid in skipped:
            record(nodeid, "skipped")

        cls._save_history(history)
        return cls.analyze(history)

    @classmethod
    def analyze(cls, history: Dict[str, List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Classifies every test with recorded history. A test is 'flaky' only if it has both
        passed and failed at least once across recorded runs — not merely reran within a
        session, and not simply always-failing."""
        history = history if history is not None else cls._load_history()
        flaky = []
        for nodeid, records in history.items():
            statuses = [r["status"] for r in records if r["status"] in ("passed", "failed")]
            if len(statuses) < 2:
                continue
            passed_count = statuses.count("passed")
            failed_count = statuses.count("failed")
            if passed_count > 0 and failed_count > 0:
                flaky.append({
                    "test": nodeid,
                    "runs_considered": len(statuses),
                    "passed": passed_count,
                    "failed": failed_count,
                    "flake_rate": round(failed_count / len(statuses), 2),
                    "in_session_reruns_total": sum(r.get("reruns", 0) for r in records),
                    "recent_history": [r["status"] for r in records[-10:]],
                })
        flaky.sort(key=lambda x: x["flake_rate"], reverse=True)
        return {"flaky_tests": flaky, "total_tests_tracked": len(history)}

    @classmethod
    def write_report(cls, report: Dict[str, Any], out_dir: Path) -> None:
        out_dir.mkdir(parents=True, exist_ok=True)
        json_path = out_dir / "flaky_tests_report.json"
        md_path = out_dir / "flaky_tests_report.md"

        try:
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(report, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to write flaky_tests_report.json: {e}")

        flaky = report.get("flaky_tests", [])
        lines = [
            "# Flaky Test Report",
            "",
            f"Tests with recorded history: {report.get('total_tests_tracked', 0)}",
            "",
        ]
        if not flaky:
            lines.append(
                "No flaky tests detected yet. A test needs at least 2 recorded runs with a mix "
                "of pass/fail outcomes to be classified as flaky — this builds up as the suite "
                "runs over time, it isn't computed from a single session."
            )
        else:
            lines.append(f"**{len(flaky)} flaky test(s) detected:**")
            lines.append("")
            lines.append("| Test | Runs | Passed | Failed | Flake Rate | Recent History (oldest → newest) |")
            lines.append("|---|---|---|---|---|---|")
            for entry in flaky:
                hist = " → ".join(s[0].upper() for s in entry["recent_history"])
                lines.append(
                    f"| `{entry['test']}` | {entry['runs_considered']} | {entry['passed']} | "
                    f"{entry['failed']} | {entry['flake_rate'] * 100:.0f}% | {hist} |"
                )
        try:
            with open(md_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
        except Exception as e:
            logger.warning(f"Failed to write flaky_tests_report.md: {e}")
