import re
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class PipelineHealthReview:
    """End-of-pipeline Framework Health Review (changes2.md Phase 3).

    Runs once after a `prepare`/`execute` pipeline run finishes — success, warnings, or a hard
    abort — and produces a single overall readiness assessment by reading what the pipeline
    itself already recorded: each stage's own persisted state (core/state_manager.py), Phase 1's
    failure RCA and Phase 2's quality observations (both surfaced via root_cause_analysis.md and,
    for the observations, PipelineContext). Purely read-only analysis of data that already
    exists — this never re-runs, modifies, or gates any existing stage or pipeline logic.
    """

    _REPORT_FILENAME = "pipeline_health_review.md"

    @classmethod
    def generate(
        cls,
        stage_order: List[str],
        *,
        suite_type: str,
        feature: Optional[str],
        state_manager: Any = None,
        stage_statuses: Optional[List[Dict[str, Any]]] = None,
        pipeline_context: Any = None,
        report_dir: Optional[Path] = None,
        outcome: str = "completed",
    ) -> Dict[str, Any]:
        """`outcome` is "completed" (pipeline reached its natural end, with or without
        warnings/failures recorded per-stage) or "aborted" (a stage failure triggered an
        immediate process exit) — set by the caller, since only the orchestrator knows which
        code path led here.

        Per-stage status comes from one of two generic sources depending on the caller: pass
        `state_manager` (core/state_manager.py) when the pipeline persists real per-stage state
        files — the `prepare` pipeline's `_execute_stage_with_recovery` does. Pass
        `stage_statuses` directly (a list of dicts in the same shape `_collect_stage_statuses`
        below produces) when the caller already tracks outcomes itself in-memory — the `execute`
        pipeline's lifecycle stages (`_run_execution_stage`) don't write to state_manager at all,
        so `run_execution` builds this list itself around its own stage loop instead."""
        try:
            if stage_statuses is None:
                stage_statuses = cls._collect_stage_statuses(stage_order, state_manager)
            else:
                # A caller-supplied list may only cover stages actually attempted this run (e.g.
                # a loop that stopped early on abort) — fill in the rest of stage_order as
                # "Pending" so "not reached" stages are still visible, the same as the
                # state_manager path already gives for free.
                by_name = {s["stage_name"]: s for s in stage_statuses}
                stage_statuses = [
                    by_name.get(name, PipelineHealthReview.make_stage_status(name, "Pending"))
                    for name in stage_order
                ]
            quality_observations = (
                pipeline_context.get_quality_observations() if pipeline_context is not None else []
            )
            degradations = (
                pipeline_context.get_degradations() if pipeline_context is not None else []
            )
            rca_failure_labels, rca_quality_labels = cls._scan_rca_report(report_dir)

            assessment = cls._assess(stage_statuses, quality_observations, degradations, outcome)
            report_path = cls._write_report(
                stage_statuses=stage_statuses,
                quality_observations=quality_observations,
                degradations=degradations,
                rca_failure_labels=rca_failure_labels,
                rca_quality_labels=rca_quality_labels,
                assessment=assessment,
                suite_type=suite_type,
                feature=feature,
                outcome=outcome,
                report_dir=report_dir,
            )
            print(
                f"[Health Review] Pipeline health review written to {report_path} "
                f"(Overall Health: {assessment['overall_health']})."
            )
            return {"assessment": assessment, "report_path": str(report_path)}
        except Exception as e:
            print(f"[Health Review] Generation itself failed (non-fatal): {e}")
            return {}

    @staticmethod
    def _collect_stage_statuses(stage_order: List[str], state_manager: Any) -> List[Dict[str, Any]]:
        statuses = []
        for stage_name in stage_order:
            state = state_manager.get_stage_state(stage_name)
            status = state.get("status", "Pending")
            # A stage left in "Running" with no end_time means it started but the process exited
            # (or crashed) before it could finish this run — a hard abort mid-stage, not
            # literally still in progress. Treat it as failed for review purposes.
            if status == "Running" and not state.get("end_time"):
                status = "Failed (Interrupted)"
            declared_artifacts = state.get("generated_artifacts", []) or []
            artifacts_present = [a for a in declared_artifacts if PipelineHealthReview._safe_exists(a)]
            statuses.append({
                "stage_name": stage_name,
                "status": status,
                "retry_count": state.get("retry_count", 0),
                "hitl_decision": state.get("hitl_decision"),
                "declared_artifacts": declared_artifacts,
                "artifacts_present": artifacts_present,
                "artifacts_complete": len(artifacts_present) == len(declared_artifacts),
            })
        return statuses

    @staticmethod
    def _scan_rca_report(report_dir: Optional[Path]) -> Tuple[List[str], List[str]]:
        """Reads root_cause_analysis.md (if present) and extracts which stage each Phase 1
        failure section / Phase 2 quality section belongs to, by matching the same header shapes
        RCAEngine itself writes ("## <label> — <timestamp>" for failures, "### <label> —
        <timestamp>" for quality entries where <label> is "<stage_name> (Stage N)" or just
        "<stage_name>")."""
        report_dir = report_dir or (Path(__file__).parent.parent / "artifacts")
        rca_path = report_dir / "root_cause_analysis.md"
        if not rca_path.exists():
            return [], []
        try:
            content = rca_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return [], []
        failure_labels = re.findall(r"^## (.+?) — \d{4}-\d{2}-\d{2}", content, re.MULTILINE)
        quality_labels = re.findall(r"^### (.+?) — \d{4}-\d{2}-\d{2}", content, re.MULTILINE)
        return failure_labels, quality_labels

    @classmethod
    def _assess(
        cls, stage_statuses: List[Dict[str, Any]], quality_observations: List[Dict[str, Any]],
        degradations: List[Dict[str, Any]], outcome: str,
    ) -> Dict[str, Any]:
        total = len(stage_statuses)
        succeeded = sum(1 for s in stage_statuses if s["status"] in ("Approved", "Completed"))
        failed = [s for s in stage_statuses if "Failed" in s["status"]]
        skipped = [s for s in stage_statuses if s["status"] == "Skipped"]
        not_reached = [s for s in stage_statuses if s["status"] == "Pending"]
        incomplete_artifacts = [s for s in stage_statuses if s["declared_artifacts"] and not s["artifacts_complete"]]

        critical_degradations = [d for d in degradations if d.get("severity") == "critical"]
        high_quality_issues = [q for q in quality_observations if q.get("severity") == "High"]

        # Deterministic, generic classification — same rules regardless of which stage_order or
        # feature this is. Ordered worst-to-best; first matching band wins.
        if failed or critical_degradations or outcome == "aborted":
            overall_health = "Critical"
        elif high_quality_issues or incomplete_artifacts or not_reached:
            overall_health = "Needs Improvement"
        elif quality_observations or skipped or degradations:
            overall_health = "Fair" if len(quality_observations) > 3 else "Good"
        else:
            overall_health = "Excellent"

        if failed or critical_degradations or outcome == "aborted":
            readiness = "Not ready — resolve the failed stage(s)/critical degradation(s) below before relying on generated output."
        elif quality_observations or degradations:
            readiness = "Ready with caution — review the quality observations/degradations below before treating output as production-grade."
        else:
            readiness = "Ready — no failures, degradations, or quality concerns detected this run."

        major_issues = (
            [f"Stage failed: {s['stage_name']} (status: {s['status']}, retries: {s['retry_count']})" for s in failed]
            + [f"Critical degradation: {d.get('stage')} — {d.get('reason')}" for d in critical_degradations]
        )
        minor_issues = (
            [f"Quality concern [{q.get('severity')}]: {q.get('stage')} — {q.get('observation')}" for q in quality_observations]
            + [f"Stage skipped: {s['stage_name']}" for s in skipped]
            + [f"Degradation [{d.get('severity')}]: {d.get('stage')} — {d.get('reason')}" for d in degradations if d.get("severity") != "critical"]
        )
        risks = [f"Artifacts incomplete for stage: {s['stage_name']} ({len(s['artifacts_present'])}/{len(s['declared_artifacts'])} present)" for s in incomplete_artifacts]
        if not_reached:
            risks.append(
                f"{len(not_reached)} stage(s) never reached this run: "
                + ", ".join(s["stage_name"] for s in not_reached)
            )

        return {
            "total_stages": total,
            "succeeded": succeeded,
            "failed_count": len(failed),
            "skipped_count": len(skipped),
            "not_reached_count": len(not_reached),
            "critical_degradation_count": len(critical_degradations),
            "overall_health": overall_health,
            "readiness": readiness,
            "major_issues": major_issues,
            "minor_issues": minor_issues,
            "risks": risks,
        }

    @classmethod
    def _write_report(
        cls, *, stage_statuses, quality_observations, degradations, rca_failure_labels,
        rca_quality_labels, assessment, suite_type, feature, outcome, report_dir,
    ) -> Path:
        report_dir = report_dir or (Path(__file__).parent.parent / "artifacts")
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / cls._REPORT_FILENAME
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        lines: List[str] = []
        lines.append("# Pipeline Health Review\n\n")
        lines.append(
            "Automatically generated once after every `prepare`/`execute` pipeline run finishes "
            "— success, warnings, or a hard abort — by reading what the run itself already "
            "recorded (stage state, Phase 1 failure RCA, Phase 2 quality observations). See "
            "core/pipeline_health_review.py. This file is overwritten fresh each run — it "
            "reflects only the most recent one, unlike root_cause_analysis.md's running log.\n\n---\n\n"
        )

        lines.append("## Pipeline Summary\n\n")
        lines.append(f"- **Suite**: {suite_type} | **Feature**: {feature or 'N/A'}\n")
        lines.append(f"- **Reviewed At**: {timestamp}\n")
        lines.append(f"- **Outcome**: {'Aborted' if outcome == 'aborted' else 'Completed'}\n")
        lines.append(
            f"- **Stages**: {assessment['succeeded']}/{assessment['total_stages']} succeeded, "
            f"{assessment['failed_count']} failed, {assessment['skipped_count']} skipped, "
            f"{assessment['not_reached_count']} not reached\n\n"
        )

        lines.append("## Stage-by-Stage Status\n\n")
        lines.append("| Stage | Status | Retries | Artifacts | RCA Failure Report? | Quality Observation? |\n")
        lines.append("| --- | --- | --- | --- | --- | --- |\n")
        for s in stage_statuses:
            has_rca_failure = "Yes" if any(s["stage_name"] in lbl for lbl in rca_failure_labels) else "No"
            has_quality_obs = "Yes" if any(s["stage_name"] in lbl for lbl in rca_quality_labels) else "No"
            artifacts_note = (
                f"{len(s['artifacts_present'])}/{len(s['declared_artifacts'])}"
                if s["declared_artifacts"] else "N/A"
            )
            lines.append(
                f"| {s['stage_name']} | {s['status']} | {s['retry_count']} | {artifacts_note} | "
                f"{has_rca_failure} | {has_quality_obs} |\n"
            )
        lines.append("\n")

        lines.append("## Failed Stages\n\n")
        failed = [s for s in stage_statuses if "Failed" in s["status"]]
        lines.append(
            "".join(f"- **{s['stage_name']}** — status: {s['status']}, retries: {s['retry_count']}\n" for s in failed)
            if failed else "None.\n"
        )
        lines.append("\n")

        lines.append("## Warning Summary\n\n")
        lines.append(
            "".join(f"- [{d.get('severity', 'warning').upper()}] {d.get('stage')}: {d.get('reason')}\n" for d in degradations)
            if degradations else "No degradations recorded this run.\n"
        )
        lines.append("\n")

        lines.append("## Quality Observations\n\n")
        lines.append(
            "".join(f"- [{q.get('severity')}] {q.get('stage')}: {q.get('observation')}\n" for q in quality_observations)
            if quality_observations else "No quality observations recorded this run.\n"
        )
        lines.append("\n")

        lines.append("## Overall Framework Health\n\n")
        lines.append(f"**{assessment['overall_health']}**\n\n")

        lines.append("## Overall Readiness Assessment\n\n")
        lines.append(f"{assessment['readiness']}\n\n")

        lines.append("## Recommendations for Improvement\n\n")
        lines.append("### Major Issues\n")
        lines.append(cls._bullet_or_none(assessment["major_issues"]))
        lines.append("\n### Minor Issues\n")
        lines.append(cls._bullet_or_none(assessment["minor_issues"]))
        lines.append("\n### Risks\n")
        lines.append(cls._bullet_or_none(assessment["risks"]))
        lines.append("\n### Suggested Priorities\n")
        priorities: List[str] = []
        if assessment["failed_count"]:
            priorities.append("Resolve failed/interrupted stage(s) first — see Failed Stages above and the matching entries in root_cause_analysis.md.")
        if assessment["critical_degradation_count"]:
            priorities.append("Resolve critical degradation(s) — see Major Issues above; generated output for the affected stage(s) is built on fallback/stub data.")
        if assessment["risks"]:
            priorities.append("Investigate incomplete artifacts and any stage never reached this run.")
        if quality_observations:
            priorities.append("Review Quality Observations above, starting with High severity, before trusting generated output.")
        if not priorities:
            priorities.append("No outstanding priorities — this run is clean.")
        lines.append("\n".join(f"{i+1}. {p}" for i, p in enumerate(priorities)) + "\n")

        report_path.write_text("".join(lines), encoding="utf-8")
        return report_path

    @staticmethod
    def _bullet_or_none(items: List[str]) -> str:
        if not items:
            return "None.\n"
        return "\n".join(f"- {i}" for i in items) + "\n"

    @staticmethod
    def _safe_exists(rel_path: str) -> bool:
        """Most declared artifact_paths are relative to qa-framework/ (cwd whenever the
        orchestrator runs), but at least one (Requirements Loading's requirements_analysis.md)
        is genuinely relative to its parent instead — orchestrator.py's own
        validate_stage_artifacts independently checks it as Path("../requirements_analysis.md").
        Rather than hardcode that one stage by name, try both bases generically: this correctly
        resolves the convention every other stage uses, and gracefully falls back for any stage
        whose artifact happens to live one directory up too."""
        try:
            if Path(rel_path).exists():
                return True
            return Path("..", rel_path).exists()
        except OSError:
            return False

    @staticmethod
    def make_stage_status(
        stage_name: str, status: str, *, retry_count: int = 0, artifact_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Builds a single stage-status entry in the shape `generate(stage_statuses=...)` expects
        — for callers (like run_execution) that track their own stage outcomes in-memory instead
        of through state_manager, so they don't need to duplicate this dict's shape by hand."""
        declared_artifacts = artifact_paths or []
        artifacts_present = [a for a in declared_artifacts if PipelineHealthReview._safe_exists(a)]
        return {
            "stage_name": stage_name,
            "status": status,
            "retry_count": retry_count,
            "hitl_decision": None,
            "declared_artifacts": declared_artifacts,
            "artifacts_present": artifacts_present,
            "artifacts_complete": len(artifacts_present) == len(declared_artifacts),
        }
