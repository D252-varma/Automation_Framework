import datetime
import json
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional


class RCAEngine:
    """Generic, stage-agnostic Root Cause Analysis engine (changes2.md Phase 1 + Phase 2).

    Phase 1 — failure RCA: invoked automatically whenever a pipeline stage fails — from either
    `orchestrator.py`'s `_execute_stage_with_recovery` (prepare pipeline: UI + API, all 15+
    stages) or `_run_execution_stage` (execute pipeline lifecycle) — before the existing
    retry/HITL/abort handling proceeds. Collects whatever evidence is actually available and
    classifies the failure using pattern matching over the exception's own text and generic
    filesystem checks. No stage-specific or website-specific logic anywhere here: every signal
    used (exception type/message/traceback, which input/output artifact paths exist, recent log
    lines, prior stage outputs) is already generic to any stage, so this works unmodified for
    every current and future pipeline stage.

    Phase 2 — quality RCA: invoked automatically whenever a stage completes SUCCESSFULLY, to
    catch weak/incomplete output the pipeline would otherwise silently carry downstream (very
    few items discovered, near-empty text, low-confidence fields, near-empty artifact files).
    Purely observational — never raises, never marks a successful stage as failed, never alters
    the value returned to the caller. Generic the same way Phase 1 is: every check is a
    structural/threshold heuristic applied to whatever shape a stage's own output_data or
    artifact files happen to take, not a rule keyed to a specific stage's name or schema.
    """

    _REPORT_FILENAME = "root_cause_analysis.md"

    # Phase 2 generic quality thresholds — deliberately conservative (only flag the extreme end:
    # empty or near-empty) since no stage-specific "expected count" knowledge is allowed here.
    # A stage-aware evaluator could use tighter, per-stage thresholds; this can't without
    # violating the "no stage-specific logic" constraint, so it trades precision for genericity.
    _MIN_LIST_ITEMS = 2       # lists with 0 or 1 item are flagged; 2+ is left alone
    _MIN_TEXT_CHARS = 80      # roughly one short sentence — below this, text output is near-empty
    _MIN_CONFIDENCE_SCORE = 50   # generic 0-100-scale confidence/score field threshold
    _MIN_ARTIFACT_BYTES = 10     # a file this small is essentially "{}"/"[]"/empty string
    _PAYLOAD_KEYS = (
        "output", "markdown_output", "json_output", "elements", "data", "content",
        "results", "cases", "flows", "pages", "endpoints", "scenarios",
    )

    # (root cause label, [substrings to match against the lowercased exception type + message +
    # traceback]) — checked in order, first match wins. Deliberately broader than
    # agents/healer_agent.py's classifier, which targets live browser/test-execution failures
    # during `execute`'s pytest run; this targets pipeline *stage* failures (config, IO, LLM/API,
    # code-gen, data) across both `prepare` and `execute`.
    _ROOT_CAUSE_PATTERNS = [
        ("Missing Input/Output Artifact", ["no such file or directory", "filenotfounderror"]),
        ("Malformed JSON Artifact", ["jsondecodeerror", "expecting value", "expecting property name"]),
        ("LLM/API Rate Limiting", ["429", "rate limit", "quota exceeded", "resourceexhausted"]),
        ("LLM/API Service Unavailable", ["503", "service unavailable", "internal error"]),
        ("Network/Connectivity Failure", [
            "connection refused", "connection reset", "timed out", "timeout",
            "name_not_resolved", "getaddrinfo", "err_connection", "err_internet_disconnected",
        ]),
        ("Filesystem Permission Issue", ["permission denied", "permissionerror", "access is denied"]),
        ("Generated Code Compilation Failure", ["syntaxerror", "indentationerror", "compilation check"]),
        ("Missing Configuration/Data Key", ["keyerror"]),
        ("Missing Dependency/Module", ["modulenotfounderror", "importerror", "no module named"]),
        ("Element/Locator Resolution Failure", ["no element found", "strict mode violation", "not visible"]),
        ("Browser/Automation Driver Failure", [
            "playwright", "browser has been closed", "target page, context or browser",
            "sync api inside the asyncio loop",
        ]),
        ("Invalid or Incomplete Input Data", ["valueerror", "is empty", "missing"]),
    ]

    _RECOMMENDATIONS = {
        "Missing Input/Output Artifact": (
            "Verify the upstream stage that should have produced this file actually completed "
            "and wrote to the expected path; re-run from that stage (--from-stage) if needed."
        ),
        "Malformed JSON Artifact": (
            "Inspect the offending file for truncated or invalid JSON (often caused by a "
            "partially-written file from an earlier interrupted run); regenerate it."
        ),
        "LLM/API Rate Limiting": (
            "Reduce parallel LLM calls (max_parallel_agents in qa.yaml) or wait before retrying; "
            "check LlmExecutionManager's queue/backoff settings."
        ),
        "LLM/API Service Unavailable": (
            "Transient upstream outage — retry the stage; if persistent, check the LLM "
            "provider's status page."
        ),
        "Network/Connectivity Failure": (
            "Verify the target site/API is reachable from this environment; check "
            "DNS/VPN/firewall configuration and the accessibility report in "
            "artifacts/ui/environment/."
        ),
        "Filesystem Permission Issue": (
            "Check file/directory ownership and permissions for the framework's working "
            "directories (artifacts/, logs/, element_repository/)."
        ),
        "Generated Code Compilation Failure": (
            "Inspect the generated script for syntax errors — likely an LLM output formatting "
            "issue; regenerate or fix manually."
        ),
        "Missing Configuration/Data Key": (
            "A required key was absent from a config file or data structure the stage expected; "
            "check qa.yaml, the active site config, or the upstream artifact's schema."
        ),
        "Missing Dependency/Module": (
            "Install the missing Python package or Node/npx dependency; check requirements.txt "
            "and that `npx @playwright/mcp` is reachable."
        ),
        "Element/Locator Resolution Failure": (
            "The target site's DOM likely diverged from the captured element repository; "
            "re-run the Smart Element Discovery Engine for this feature."
        ),
        "Browser/Automation Driver Failure": (
            "A Playwright driver/browser-context conflict occurred; verify no stage/test starts "
            "its own sync_playwright() instance alongside BrowserManager's single instance."
        ),
        "Invalid or Incomplete Input Data": (
            "An upstream stage produced empty or malformed data; check its output artifact for "
            "completeness before this stage consumed it."
        ),
        "Unclassified — Manual Review Required": (
            "No known failure pattern matched. Review the exception traceback and evidence "
            "collected above manually."
        ),
    }

    @classmethod
    def analyze(
        cls,
        stage_name: str,
        exception: Exception,
        *,
        stage_num: Optional[int] = None,
        duration: Optional[float] = None,
        retries: int = 0,
        checksum_inputs: tuple = (),
        artifact_paths: Optional[List[str]] = None,
        pipeline_context: Any = None,
        report_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """Collects evidence for a single stage failure, classifies a likely root cause, and
        appends a structured section to root_cause_analysis.md. Never raises — a bug in RCA
        itself must never mask, replace, or interrupt the original stage failure's existing
        retry/HITL/abort handling."""
        try:
            evidence = cls._collect_evidence(
                stage_name, exception, stage_num=stage_num, duration=duration, retries=retries,
                checksum_inputs=checksum_inputs, artifact_paths=artifact_paths,
                pipeline_context=pipeline_context,
            )
            finding = cls._classify(evidence)
            report_path = cls._write_report(evidence, finding, report_dir=report_dir)
            print(
                f"[RCA Engine] Root cause analysis for '{stage_name}' written to {report_path} "
                f"(likely cause: {finding['root_cause']}, confidence: {finding['confidence']})."
            )
            return {"evidence": evidence, "finding": finding, "report_path": str(report_path)}
        except Exception as rca_error:
            print(f"[RCA Engine] Analysis itself failed (non-fatal, original failure handling continues): {rca_error}")
            return {}

    @classmethod
    def _collect_evidence(
        cls, stage_name: str, exception: Exception, *, stage_num, duration, retries,
        checksum_inputs, artifact_paths, pipeline_context,
    ) -> Dict[str, Any]:
        evidence: Dict[str, Any] = {
            "stage_name": stage_name,
            "stage_num": stage_num,
            "failure_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "duration_seconds": round(duration, 2) if duration is not None else None,
            "retries_before_failure": retries,
            "exception_type": type(exception).__name__,
            "exception_message": str(exception),
            "traceback": traceback.format_exc(),
        }

        # Input artifacts: checksum_inputs is whatever a stage passed to fingerprint its own
        # inputs — often file paths, sometimes raw content strings. Generic check: anything that
        # looks like a path gets an existence check; nothing here assumes what the path means.
        input_artifacts = []
        for item in checksum_inputs or ():
            if isinstance(item, str) and len(item) < 500 and (
                "/" in item or "\\" in item or item.endswith((".md", ".json", ".yaml", ".yml", ".py"))
            ):
                p = Path(item)
                try:
                    input_artifacts.append(
                        {"path": str(p), "status": "present", "size_bytes": p.stat().st_size}
                        if p.exists() else {"path": str(p), "status": "MISSING"}
                    )
                except OSError:
                    pass
        evidence["input_artifacts"] = input_artifacts

        # Expected output artifacts for this stage (if the caller declared any) — which already
        # exist (partial output from before the failure) vs never got created.
        output_artifacts = []
        for rel_path in (artifact_paths or []):
            try:
                p = Path(rel_path)
                output_artifacts.append({"path": rel_path, "status": "present" if p.exists() else "MISSING"})
            except OSError:
                pass
        evidence["expected_output_artifacts"] = output_artifacts

        # Prior stage outputs / degradations already recorded this run via PipelineContext —
        # available generically for whichever stages ran before this one failed.
        if pipeline_context is not None:
            try:
                snap = pipeline_context.snapshot()
                evidence["stages_completed_before_failure"] = snap.get("stage_outputs_recorded", [])
                evidence["prior_degradations"] = snap.get("degradations", [])
                evidence["feature"] = snap.get("feature")
                evidence["suite_type"] = snap.get("suite_type")
            except Exception:
                pass

        # Recent shared framework log tail — generic, not stage-specific: whatever the last N
        # lines say, regardless of which module/stage wrote them.
        evidence["recent_log_lines"] = cls._tail_log(Path("logs/orchestrator.log"), n=25)

        # Browser/API evidence, if any exists — generic recency listing only, no interpretation
        # of specific selectors/endpoints (that would be stage/site-specific).
        evidence["browser_evidence"] = (
            cls._recent_files(Path("artifacts/screenshots"), n=3)
            + cls._recent_files(Path("artifacts/traces"), n=3)
        )
        evidence["api_evidence"] = cls._recent_files(Path("artifacts/network_intelligence"), n=3)

        # Configuration snapshot — generic identifiers only, never credentials.
        try:
            from core.config_manager import ConfigManager
            evidence["configuration"] = {
                "site": ConfigManager.get("site"),
                "environment": ConfigManager.get("environment"),
                "base_url": ConfigManager.get("base_url"),
            }
        except Exception:
            evidence["configuration"] = {}

        return evidence

    @staticmethod
    def _tail_log(path: Path, n: int) -> List[str]:
        if not path.exists():
            return []
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
            return [line.rstrip("\n") for line in lines[-n:]]
        except Exception:
            return []

    @staticmethod
    def _recent_files(directory: Path, n: int) -> List[str]:
        if not directory.exists():
            return []
        try:
            files = sorted(
                (p for p in directory.glob("*") if p.is_file()),
                key=lambda p: p.stat().st_mtime, reverse=True,
            )
            return [str(f) for f in files[:n]]
        except Exception:
            return []

    @classmethod
    def _classify(cls, evidence: Dict[str, Any]) -> Dict[str, Any]:
        text = f"{evidence['exception_type']} {evidence['exception_message']} {evidence['traceback']}".lower()

        for label, needles in cls._ROOT_CAUSE_PATTERNS:
            if any(needle in text for needle in needles):
                return cls._build_finding(label, confidence="High")

        missing_inputs = [a for a in evidence.get("input_artifacts", []) if a["status"] == "MISSING"]
        if missing_inputs:
            return cls._build_finding("Missing Input/Output Artifact", confidence="Medium")

        return cls._build_finding("Unclassified — Manual Review Required", confidence="Low")

    @classmethod
    def _build_finding(cls, root_cause: str, confidence: str) -> Dict[str, Any]:
        return {
            "root_cause": root_cause,
            "confidence": confidence,
            "recommended_solution": cls._RECOMMENDATIONS.get(
                root_cause, "Review the evidence collected above."
            ),
        }

    @classmethod
    def _write_report(cls, evidence: Dict[str, Any], finding: Dict[str, Any], report_dir: Optional[Path]) -> Path:
        report_dir = report_dir or (Path(__file__).parent.parent / "artifacts")
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / cls._REPORT_FILENAME

        section = cls._render_section(evidence, finding)
        # Append — a single pipeline run can hit more than one stage failure (e.g. interactive
        # mode's Skip-and-continue), and a running history of failures across a session is itself
        # useful evidence for Phase 3's end-of-pipeline health review.
        mode = "a" if report_path.exists() else "w"
        with open(report_path, mode, encoding="utf-8") as f:
            if mode == "w":
                f.write("# Root Cause Analysis Report\n\n")
                f.write(
                    "Automatically generated by RCAEngine whenever a pipeline stage fails. Each "
                    "failure appends a new dated section below — nothing here is manually "
                    "written or hardcoded per-site (see core/rca_engine.py).\n\n---\n\n"
                )
            f.write(section)
        return report_path

    @staticmethod
    def _render_section(evidence: Dict[str, Any], finding: Dict[str, Any]) -> str:
        lines: List[str] = []
        stage_label = evidence["stage_name"] + (f" (Stage {evidence['stage_num']})" if evidence.get("stage_num") else "")
        lines.append(f"## {stage_label} — {evidence['failure_time']}\n\n")
        lines.append(f"- **Failed Stage**: {stage_label}\n")
        lines.append(f"- **Failure Time**: {evidence['failure_time']}\n")
        lines.append(f"- **Failure Summary**: `{evidence['exception_type']}: {evidence['exception_message']}`\n")

        lines.append("\n### Symptoms Observed\n")
        retries = evidence.get("retries_before_failure", 0)
        lines.append(
            f"- Stage ran for {evidence.get('duration_seconds', 'unknown')}s before failing, "
            f"after {retries} retr{'y' if retries == 1 else 'ies'}.\n"
        )
        missing_out = [a["path"] for a in evidence.get("expected_output_artifacts", []) if a["status"] == "MISSING"]
        if missing_out:
            lines.append(f"- Expected output artifact(s) never created: {', '.join(missing_out)}\n")
        missing_in = [a["path"] for a in evidence.get("input_artifacts", []) if a["status"] == "MISSING"]
        if missing_in:
            lines.append(f"- Referenced input artifact(s) missing: {', '.join(missing_in)}\n")
        if not missing_out and not missing_in:
            lines.append("- No missing input/output artifacts detected — failure occurred mid-execution.\n")

        lines.append("\n### Evidence Collected\n")
        lines.append(f"- **Exception Type**: {evidence['exception_type']}\n")
        lines.append(f"- **Exception Message**: {evidence['exception_message']}\n")
        if evidence.get("feature"):
            lines.append(f"- **Feature**: {evidence['feature']} | **Suite**: {evidence.get('suite_type')}\n")
        if evidence.get("stages_completed_before_failure"):
            lines.append(
                f"- **Stages completed successfully before this failure**: "
                f"{', '.join(evidence['stages_completed_before_failure'])}\n"
            )
        if evidence.get("input_artifacts"):
            lines.append(f"- **Input artifacts checked**: `{json.dumps(evidence['input_artifacts'])}`\n")
        if evidence.get("expected_output_artifacts"):
            lines.append(f"- **Expected output artifacts checked**: `{json.dumps(evidence['expected_output_artifacts'])}`\n")
        if evidence.get("configuration"):
            lines.append(f"- **Configuration snapshot**: `{json.dumps(evidence['configuration'])}`\n")
        if evidence.get("browser_evidence"):
            lines.append(f"- **Recent browser evidence (screenshots/traces)**: {evidence['browser_evidence']}\n")
        if evidence.get("api_evidence"):
            lines.append(f"- **Recent API/network evidence**: {evidence['api_evidence']}\n")
        if evidence.get("prior_degradations"):
            lines.append(f"- **Degradations already recorded this run**: `{json.dumps(evidence['prior_degradations'])}`\n")
        if evidence.get("recent_log_lines"):
            lines.append("- **Recent framework log tail**:\n```\n" + "\n".join(evidence["recent_log_lines"]) + "\n```\n")

        lines.append("\n### Stack Trace\n")
        lines.append("```\n" + evidence.get("traceback", "").strip() + "\n```\n")

        lines.append("\n### Root Cause\n")
        lines.append(f"{finding['root_cause']}\n")

        lines.append("\n### Impact\n")
        lines.append(
            f"Stage '{evidence['stage_name']}' could not complete, blocking any downstream stage "
            f"that depends on its output.\n"
        )

        lines.append("\n### Recommended Solution\n")
        lines.append(f"{finding['recommended_solution']}\n")

        lines.append("\n### Suggested Next Steps\n")
        lines.append(
            "1. Review the evidence and stack trace above.\n"
            "2. Address the likely root cause.\n"
            "3. Re-run the pipeline (resume via `--from-stage`, or `--reset-state` for a clean run).\n"
        )

        lines.append("\n### Confidence Level\n")
        lines.append(f"{finding['confidence']}\n")

        lines.append("\n---\n\n")
        return "".join(lines)

    # ------------------------------------------------------------------
    # Phase 2: RCA for warnings & quality issues (changes2.md)
    # ------------------------------------------------------------------

    @classmethod
    def assess_quality(
        cls,
        stage_name: str,
        output_data: Any,
        *,
        stage_num: Optional[int] = None,
        artifact_paths: Optional[List[str]] = None,
        pipeline_context: Any = None,
        report_dir: Optional[Path] = None,
    ) -> List[Dict[str, Any]]:
        """Inspects a SUCCESSFULLY completed stage's own output for generic signs of weak or
        incomplete quality. Never raises, never returns anything the caller is expected to act
        on — purely observational, exactly like a print statement with structure. Any observation
        found is appended to root_cause_analysis.md's Quality Observations and returned so a
        future Phase 3 health review can also read it in-memory within the same process."""
        try:
            observations = cls._inspect_output(output_data, artifact_paths or [])
            for obs in observations:
                cls._append_quality_observation(stage_name, stage_num, obs, report_dir=report_dir)
                print(
                    f"[RCA Engine] Quality observation for '{stage_name}' "
                    f"[{obs['severity']}]: {obs['observation']}"
                )
            if pipeline_context is not None and observations:
                try:
                    pipeline_context.record_quality_observations(stage_name, observations)
                except AttributeError:
                    # PipelineContext predates Phase 2 (or a test double without the method) —
                    # quality RCA must still work standalone without it.
                    pass
            return observations
        except Exception as rca_error:
            print(f"[RCA Engine] Quality assessment itself failed (non-fatal): {rca_error}")
            return []

    @classmethod
    def _inspect_output(cls, output_data: Any, artifact_paths: List[str]) -> List[Dict[str, Any]]:
        findings: List[Dict[str, Any]] = []
        findings.extend(cls._check_value_shape(output_data))
        findings.extend(cls._check_low_confidence_fields(output_data))
        findings.extend(cls._check_artifact_files(artifact_paths))
        return findings

    @classmethod
    def _check_value_shape(cls, value: Any, path: str = "output") -> List[Dict[str, Any]]:
        """Generic emptiness/size check — works the same regardless of which stage produced
        `value`, based only on its Python shape (None / str / list / dict), not its meaning."""
        findings: List[Dict[str, Any]] = []

        if value is None:
            findings.append(cls._finding(
                observation=f"'{path}' is empty (None) despite the stage reporting success.",
                likely_cause="The stage's underlying logic (agent call, file read, or LLM response parsing) silently produced no data instead of raising.",
                impact="Any downstream stage consuming this output receives nothing to work with, and will likely surface its own low-quality or failure symptoms with a less obvious cause.",
                recommendation="Inspect the stage's implementation for a silent no-op path (e.g. a bare except swallowing an error, or a parser returning None on unexpected input).",
                severity="High",
            ))
        elif isinstance(value, str):
            # Only flag genuinely empty strings here — a "near-empty but short" length check
            # against an arbitrary Python return value is unreliable across this generic engine's
            # scope: a one-line status confirmation ("POM Validation Passed") is exactly as short
            # as a genuinely thin content blob would be, and neither this function nor a
            # stage-agnostic caller can tell those apart from length alone. The equivalent
            # "incomplete documentation" check instead runs against actual persisted .md/.txt
            # artifact files in _check_artifact_files below, where "this is meant to be a
            # document" is a real structural signal rather than a guess.
            if len(value.strip()) == 0:
                findings.append(cls._finding(
                    observation=f"'{path}' is an empty string.",
                    likely_cause="The generating step (LLM call, template render, or file read) produced no text.",
                    impact="Any report, documentation, or downstream prompt built from this text will be blank or misleading.",
                    recommendation="Check the immediate source of this string for a silent failure (e.g. an LLM call that returned None and got str()-coerced, or a template with no matching data).",
                    severity="High",
                ))
        elif isinstance(value, (list, tuple)):
            if len(value) == 0:
                findings.append(cls._finding(
                    observation=f"'{path}' is an empty list.",
                    likely_cause="Discovery/generation for this stage found or produced nothing — often a sign the source data (page, spec, requirements section) it scanned had no matching content, or a filter excluded everything.",
                    impact="Any downstream stage that iterates over this list will have nothing to act on, silently reducing coverage without an explicit failure.",
                    recommendation="Check the stage's input (the page/spec/document it was supposed to scan) for whether content genuinely doesn't exist there, or whether discovery logic missed it.",
                    severity="High",
                ))
            elif len(value) < cls._MIN_LIST_ITEMS:
                findings.append(cls._finding(
                    observation=f"'{path}' has only {len(value)} item(s) — unusually low for this kind of output.",
                    likely_cause="Similar to the empty-list case but partial: some content was found, but coverage looks thin.",
                    impact="Downstream stages will have very limited material to work with, likely producing thin coverage themselves.",
                    recommendation="Manually verify whether this reflects the real scope of the target (e.g. a genuinely small site/spec) or an incomplete scan.",
                    severity="Medium",
                ))
        elif isinstance(value, dict):
            if not value:
                findings.append(cls._finding(
                    observation=f"'{path}' is an empty dict.",
                    likely_cause="The stage's structured output builder never populated any fields.",
                    impact="Any downstream code reading specific keys from this will get defaults/None for all of them.",
                    recommendation="Trace the stage's return-value construction to find where population was skipped.",
                    severity="High",
                ))
            else:
                # Recurse into common "payload" keys so a stage that wraps its real output in
                # {"status": ..., "output": ...} / {"json_output": [...]} etc. still gets
                # inspected — these are generic wrapper-key names used broadly across this
                # codebase's agents, not any single stage's private schema.
                for k, v in value.items():
                    if k.lower() in cls._PAYLOAD_KEYS:
                        findings.extend(cls._check_value_shape(v, path=f"{path}.{k}"))
        return findings

    # Key names that contain "score" but where a LOW value is not a quality concern — the
    # opposite of confidence/quality scores, where low = untrustworthy. "Risk Score" is the
    # concrete case found during live verification: agents/testcase_agent.py's risk-based
    # prioritization scores every case 0-100 where LOW means "benign, low-priority" (e.g. a
    # cosmetic accessibility check), not "weak output" — flagging those as quality concerns was a
    # false positive purely from the word "score" overlapping with confidence-style fields like
    # element_repository's locator `stability.class.score`/`fallbacks[].confidence`, which DO mean
    # "low = untrustworthy". This is a lexical/semantic distinction (what "low" means for a given
    # kind of score), not a rule about any specific stage.
    _INVERTED_SCORE_TERMS = ("risk",)

    @classmethod
    def _check_low_confidence_fields(cls, value: Any, path: str = "output", _depth: int = 0) -> List[Dict[str, Any]]:
        """Generic scan for any dict key whose name contains 'confidence' or 'score' (but not an
        inverted-meaning score — see _INVERTED_SCORE_TERMS) and whose numeric value (assumed
        0-100 scale) is below threshold — catches "poor locator quality" / "low-confidence
        outputs" without knowing anything about locators or which stage this is."""
        findings: List[Dict[str, Any]] = []
        if _depth > 4 or value is None:
            return findings

        if isinstance(value, dict):
            for k, v in value.items():
                k_lower = k.lower()
                if (
                    isinstance(v, (int, float)) and not isinstance(v, bool)
                    and any(term in k_lower for term in ("confidence", "score"))
                    and not any(inv in k_lower for inv in cls._INVERTED_SCORE_TERMS)
                    and 0 <= v <= 100 and v < cls._MIN_CONFIDENCE_SCORE
                ):
                    findings.append(cls._finding(
                        observation=f"'{path}.{k}' = {v}, below the {cls._MIN_CONFIDENCE_SCORE} confidence/score threshold.",
                        likely_cause="The generating agent had limited signal to work with (e.g. an unverified locator, sparse DOM data, or a heuristic fallback rather than a live scan).",
                        impact="Output derived from this low-confidence value is more likely to be wrong or brittle when a downstream stage or generated test relies on it.",
                        recommendation="Review this specific field's source; consider re-running discovery/verification for it before trusting it in generated tests.",
                        severity="High" if v < 30 else "Medium",
                    ))
                elif isinstance(v, (dict, list)):
                    findings.extend(cls._check_low_confidence_fields(v, path=f"{path}.{k}", _depth=_depth + 1))
        elif isinstance(value, list):
            for i, item in enumerate(value[:50]):  # cap scan cost on very large lists
                findings.extend(cls._check_low_confidence_fields(item, path=f"{path}[{i}]", _depth=_depth + 1))
        return findings

    _DOCUMENT_ARTIFACT_SUFFIXES = (".md", ".txt")

    @classmethod
    def _check_artifact_files(cls, artifact_paths: List[str]) -> List[Dict[str, Any]]:
        """Generic near-empty-file check — existence itself is already guarded by the existing
        `validate_stage_artifacts` before a stage can reach 'Approved', so this only adds size.
        For .md/.txt artifacts specifically (documentation, context, business-flow files —
        "incomplete documentation" / "empty website context" / "empty API context" from the
        Phase 2 spec's own examples), also checks the actual text content length: a persisted
        document artifact is a genuine structural signal that "this is meant to be real prose",
        unlike an arbitrary short status string a stage happens to return (see _check_value_shape)."""
        findings: List[Dict[str, Any]] = []
        for rel_path in artifact_paths:
            try:
                p = Path(rel_path)
                if not p.exists():
                    # Most artifact_paths are relative to qa-framework/, but at least one
                    # (Requirements Loading's requirements_analysis.md) is genuinely relative to
                    # its parent — see PipelineHealthReview._safe_exists for the same fallback.
                    p = Path("..", rel_path)
                    if not p.exists():
                        continue
                size = p.stat().st_size
            except OSError:
                continue

            if size < cls._MIN_ARTIFACT_BYTES:
                findings.append(cls._finding(
                    observation=f"Generated artifact '{rel_path}' is only {size} byte(s).",
                    likely_cause="The stage wrote a near-empty file — likely a serialized empty structure ('{}'/'[]'/'') rather than real content.",
                    impact="Any downstream stage or human reviewer relying on this artifact will find it effectively unusable.",
                    recommendation="Open the file directly to confirm whether this is expected (a genuinely minimal case) or a silent generation failure.",
                    severity="Medium",
                ))
                continue

            if str(p).lower().endswith(cls._DOCUMENT_ARTIFACT_SUFFIXES):
                try:
                    text_len = len(p.read_text(encoding="utf-8", errors="ignore").strip())
                except OSError:
                    continue
                if text_len < cls._MIN_TEXT_CHARS:
                    findings.append(cls._finding(
                        observation=f"Document artifact '{rel_path}' has only {text_len} character(s) of content.",
                        likely_cause="The generating agent had very little source material to work with, or a fallback/stub path wrote placeholder text instead of real documentation.",
                        impact="Downstream stages or human reviewers relying on this document for context (business flow, site structure, API contract) will have little to go on.",
                        recommendation="Open the file directly and confirm whether this reflects genuinely minimal source content or a truncated/fallback generation worth re-running.",
                        severity="Medium",
                    ))
        return findings

    @staticmethod
    def _finding(observation: str, likely_cause: str, impact: str, recommendation: str, severity: str) -> Dict[str, Any]:
        return {
            "observation": observation,
            "likely_cause": likely_cause,
            "impact": impact,
            "recommendation": recommendation,
            "severity": severity,
        }

    @classmethod
    def _append_quality_observation(
        cls, stage_name: str, stage_num: Optional[int], obs: Dict[str, Any], report_dir: Optional[Path],
    ) -> Path:
        report_dir = report_dir or (Path(__file__).parent.parent / "artifacts")
        report_dir.mkdir(parents=True, exist_ok=True)
        report_path = report_dir / cls._REPORT_FILENAME

        stage_label = stage_name + (f" (Stage {stage_num})" if stage_num else "")
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        mode = "a" if report_path.exists() else "w"
        with open(report_path, mode, encoding="utf-8") as f:
            if mode == "w":
                f.write("# Root Cause Analysis Report\n\n")
                f.write(
                    "Automatically generated by RCAEngine whenever a pipeline stage fails or "
                    "produces a quality concern. Each event appends a new dated section below — "
                    "nothing here is manually written or hardcoded per-site (see "
                    "core/rca_engine.py).\n\n---\n\n"
                )
            if not getattr(cls, "_quality_section_header_written", False):
                f.write("## Quality Observations\n\n")
                f.write(
                    "Generated whenever a stage completes SUCCESSFULLY but its own output shows "
                    "generic signs of being weak or incomplete (near-empty text, very short "
                    "lists, low-confidence fields, near-empty artifact files). These never fail "
                    "or block the pipeline — see each entry's Recommendation for follow-up.\n\n"
                )
                cls._quality_section_header_written = True
            f.write(f"### {stage_label} — {timestamp}\n\n")
            f.write(f"- **Stage**: {stage_label}\n")
            f.write(f"- **Observation**: {obs['observation']}\n")
            f.write(f"- **Likely Cause**: {obs['likely_cause']}\n")
            f.write(f"- **Impact**: {obs['impact']}\n")
            f.write(f"- **Recommendation**: {obs['recommendation']}\n")
            f.write(f"- **Severity**: {obs['severity']}\n")
            f.write("\n---\n\n")
        return report_path
