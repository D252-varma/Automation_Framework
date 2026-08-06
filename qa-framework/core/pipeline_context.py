import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

_DEGRADATION_SEVERITIES = ("warning", "critical")


class PipelineContext:
    """Unified execution context shared by all agents (changes2.md "Missing Enterprise
    Features"). Today, cross-stage data (feature name, environment, prior stage outputs) is
    threaded through orchestrator.py by hand — each stage's closure reaches into whatever
    variables an earlier closure happened to define. That works, but nothing gives an agent (or
    a debugging session, or the health dashboard) a single place to ask "what has this run
    produced so far".

    One PipelineContext is created per orchestrator run and optionally handed to every agent via
    BaseAgent's `context` constructor argument. Deliberately NOT a replacement for
    orchestrator.py's explicit parameter passing between stages — that stays as-is, since it's
    more readable than a shared mutable bag of state for control flow. This is additive: agents
    that ignore it behave exactly as before.

    Degradation tracking (record_degradation / has_critical_degradation) is the one part of this
    object that IS load-bearing: orchestrator.py records a structured entry here whenever a
    stage's real work fails and the pipeline proceeds anyway on fallback/skipped/degraded data
    (a stub requirement-analysis dict, a non-live SEDE discovery mode, a script that fails
    generation validation, a stage a human explicitly chose to skip past). Stage 15 and `execute`'s
    Dependency Check both read the accumulated severity before proceeding — see
    `framework_building_guide/framework-architecture.md`'s "Known Limitations" section for why
    this exists: previously a fallback's only trace was a line in a warnings list nothing else
    ever consulted.
    """

    def __init__(self, suite_type: str = "ui", feature: Optional[str] = None, environment: Optional[str] = None):
        self.suite_type = suite_type
        self.feature = feature
        self.environment = environment
        self.started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._data: Dict[str, Any] = {}
        self._stage_outputs: Dict[str, Any] = {}
        self._degradations: List[Dict[str, Any]] = []
        self._quality_observations: List[Dict[str, Any]] = []

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def record_stage_output(self, stage_name: str, output: Any) -> None:
        """Called by orchestrator.py once a stage completes successfully, so any later agent (or
        a human inspecting the context) can look up what an earlier stage actually produced
        without needing its own bespoke parameter passed in."""
        self._stage_outputs[stage_name] = output

    def get_stage_output(self, stage_name: str, default: Any = None) -> Any:
        return self._stage_outputs.get(stage_name, default)

    def record_degradation(self, stage_name: str, reason: str, severity: str = "warning") -> None:
        """Records that `stage_name` produced fallback/degraded output (or was skipped past a
        failure) instead of a clean result. `severity="critical"` means this is serious enough
        that later stages/execute should not silently proceed without a human acknowledging it
        (e.g. `--ignore-degradation`); `severity="warning"` is informational only — logged, never
        blocks. Unrecognized severities are treated as "warning" rather than silently dropped, so
        a typo at a call site degrades safely instead of losing the signal entirely."""
        if severity not in _DEGRADATION_SEVERITIES:
            severity = "warning"
        self._degradations.append({
            "stage": stage_name,
            "reason": reason,
            "severity": severity,
            "recorded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })

    def get_degradations(self, min_severity: Optional[str] = None) -> List[Dict[str, Any]]:
        if min_severity is None:
            return list(self._degradations)
        if min_severity == "critical":
            return [d for d in self._degradations if d["severity"] == "critical"]
        return list(self._degradations)

    def has_critical_degradation(self) -> bool:
        return any(d["severity"] == "critical" for d in self._degradations)

    def record_quality_observations(self, stage_name: str, observations: List[Dict[str, Any]]) -> None:
        """RCAEngine.assess_quality (changes2.md Phase 2) calls this after a stage completes
        successfully but its own output shows generic signs of being weak/incomplete. Purely
        additive record-keeping — never affects pipeline flow. Kept in-memory here (unlike
        degradations, not persisted separately) since Phase 3's end-of-pipeline health review
        runs within the same process and reads this directly."""
        for obs in observations:
            self._quality_observations.append({**obs, "stage": stage_name})

    def get_quality_observations(self, min_severity: Optional[str] = None) -> List[Dict[str, Any]]:
        if min_severity is None:
            return list(self._quality_observations)
        return [o for o in self._quality_observations if o.get("severity") == min_severity]

    def save_degradation_report(self, path: Union[str, Path]) -> None:
        """Persists degradation records to disk. Necessary because `prepare` and `execute` are
        separate process invocations — this in-memory object doesn't survive between them, so a
        later `execute` run has no other way to see what `prepare` recorded."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "feature": self.feature,
                "suite_type": self.suite_type,
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "degradations": self._degradations,
            }, f, indent=2)

    @staticmethod
    def load_degradation_report(path: Union[str, Path]) -> Dict[str, Any]:
        path = Path(path)
        if not path.exists():
            return {"feature": None, "suite_type": None, "degradations": []}
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def snapshot(self) -> Dict[str, Any]:
        """A JSON-safe summary — actual stage outputs can be large/non-serializable, so this
        reports what's present rather than dumping full content (see get_stage_output for that)."""
        return {
            "suite_type": self.suite_type,
            "feature": self.feature,
            "environment": self.environment,
            "started_at": self.started_at,
            "data_keys": sorted(self._data.keys()),
            "stage_outputs_recorded": list(self._stage_outputs.keys()),
            "degradations": list(self._degradations),
            "quality_observations": list(self._quality_observations),
        }
