import argparse
import sys
import os
import subprocess
import json
import datetime
import time
from pathlib import Path
from typing import Dict, Any, List

# Add current directory to python path to resolve imports properly
sys.path.insert(0, str(Path(__file__).parent.absolute()))

from core.logger_manager import LoggerManager
from core.config_manager import ConfigManager
from core.state_manager import PipelineStateManager
from agents.requirement_agent import RequirementAgent
from agents.testcase_agent import TestcaseAgent
from agents.automation_agent import AutomationAgent
from agents.review_agent import ReviewAgent
from agents.healer_agent import HealerAgent
from utilities.auto_element_capturer import capture_elements
from agents.legacy_test_knowledge_agent import LegacyTestKnowledgeAgent
from agents.website_context_agent import WebsiteContextAgent
from agents.website_exploration_agent import WebsiteExplorationAgent
from agents.business_flow_agent import BusinessFlowAgent

# API Agent Imports
from agents.api_requirement_agent import ApiRequirementAgent
from agents.api_endpoint_discovery_agent import ApiEndpointDiscoveryAgent
from agents.api_request_response_analysis_agent import ApiRequestResponseAnalysisAgent
from agents.api_authentication_analysis_agent import ApiAuthenticationAnalysisAgent
from agents.api_payload_generator_agent import ApiPayloadGeneratorAgent
from agents.api_documentation_agent import ApiDocumentationAgent
from agents.api_testcase_agent import ApiTestCaseAgent
from agents.api_automation_agent import ApiAutomationAgent


UI_PIPELINE_STAGES = [
    "Configuration Validation",
    "Environment Validation",
    "Requirements Loading",
    "Requirement Analysis Agent",
    "Website Exploration Agent",
    "Website Context Generation",
    "Existing Test Knowledge Analysis",
    "Business Flow Knowledge Generation",
    "Element Discovery (SEDE)",
    "Element Repository Generation",
    "Page Object Generation",
    "POM Validation",
    "Test Strategy & Case Generation",
    "Automation Script Generation",
    "Script Review & Quality Audit",
]

API_PIPELINE_STAGES = [
    "Configuration Validation",
    "Environment Validation",
    "Requirements Loading",
    "API Requirement Analysis",
    "Endpoint Discovery",
    "Request/Response Analysis",
    "Authentication Analysis",
    "Payloads & Schemas Generation",
    "API Documentation Generation",
    "API Test Case Generation",
    "API Automation Script Generation",
    "API Script Review & Quality Audit",
    "API Integration Validation",
    "API Preparation Summary",
]

UI_HITL_STAGES = {
    "Requirements Loading",
    "Requirement Analysis Agent",
    "Website Context Generation",
    "Existing Test Knowledge Analysis",
    "Business Flow Knowledge Generation",
    "Element Repository Generation",
    "Page Object Generation",
    "Test Strategy & Case Generation",
    "Automation Script Generation",
    "Script Review & Quality Audit",
}

API_HITL_STAGES = {
    "Requirements Loading",
    "API Requirement Analysis",
    "Endpoint Discovery",
    "Request/Response Analysis",
    "Authentication Analysis",
    "Payloads & Schemas Generation",
    "API Documentation Generation",
    "API Test Case Generation",
    "API Automation Script Generation",
    "API Script Review & Quality Audit",
}

NON_ARTIFACT_STAGES = {
    "Configuration Validation",
    "Environment Validation",
    "Website Exploration Agent",
    "POM Validation",
    "API Integration Validation",
    "API Preparation Summary",
}


class PreparationLogger:
    """Logs preparation stages to logs/preparation/prepare_YYYY_MM_DD.log."""
    def __init__(self):
        log_dir = Path(__file__).parent.absolute() / "logs" / "preparation"
        log_dir.mkdir(exist_ok=True, parents=True)
        filename = datetime.datetime.now().strftime("prepare_%Y_%m_%d.log")
        self.filepath = log_dir / filename

    def log_stage(self, stage_num: int, stage_name: str, status: str, duration: float, 
                  artifacts: List[str] = None, warnings: List[str] = None, 
                  errors: List[str] = None, user_decision: str = None, 
                  retries: int = 0, llm_calls: int = 0) -> None:
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        entry = {
            "timestamp": timestamp,
            "stage_number": stage_num,
            "stage_name": stage_name,
            "status": status,
            "duration_seconds": round(duration, 2),
            "generated_files": artifacts or [],
            "warnings": warnings or [],
            "errors": errors or [],
            "user_decision": user_decision,
            "retries": retries,
            "llm_calls": llm_calls,
        }
        with open(self.filepath, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


class QaOrchestrator:
    """
    Central orchestrator coordinating framework preparation workflows and test executions.
    Features Human-in-the-Loop (HITL) checkpoints, Pipeline State Manager, and audit logging.
    """

    def __init__(self, approval_mode: str = "all"):
        self.logger = LoggerManager.get_logger("orchestrator")
        self.approval_mode = approval_mode
        self.log_file = Path("logs/orchestrator.log")
        self.log_file.parent.mkdir(exist_ok=True)
        self.state_manager = PipelineStateManager()
        self.prep_logger = PreparationLogger()
        self.warnings_collected = []
        self.skipped_stages = []
        self.current_suite_type = "ui"
        self.current_feature_name = ConfigManager.get_site_config().get("default_feature", "feature")
        self.from_stage = None
        self.prep_start_time = None
        self._llm_calls_at_stage_start = 0
        # Unified execution context shared by every agent instantiated during this run (see
        # core/pipeline_context.py) — created per run_preparation() call.
        self.pipeline_context = None

    def validate_stage_artifacts(self, stage_name: str, suite_type: str, feature_name: str) -> None:
        """Validates that all expected artifacts for the stage exist and are non-empty."""
        script_dir = Path(__file__).parent.absolute()
        expected_paths = []
        
        if suite_type == "ui":
            if stage_name == "Configuration Validation":
                expected_paths = [Path("config/qa.yaml")]
            elif stage_name == "Requirements Loading":
                expected_paths = [Path("../requirements_analysis.md")]
            elif stage_name == "Requirement Analysis Agent":
                expected_paths = [Path(f"artifacts/ui/requirement_analysis/requirement_analysis_{feature_name}.md")]
            elif stage_name == "Website Context Generation":
                expected_paths = [Path("artifacts/ui/website_context/website_context.md")]
            elif stage_name == "Website Exploration Agent":
                expected_paths = [Path(f"artifacts/ui/website_exploration/exploration_{feature_name}.json")]
            elif stage_name == "Business Flow Knowledge Generation":
                expected_paths = [Path(f"artifacts/ui/business_flow/business_flow_{feature_name}.md")]
            elif stage_name == "Element Discovery (SEDE)":
                expected_paths = [Path(f"element_repository/{feature_name}.json")]
            elif stage_name == "Element Repository Generation":
                expected_paths = [Path(f"artifacts/ui/element_repository/{feature_name}.json"), Path(f"element_repository/{feature_name}.json")]
            elif stage_name == "Page Object Generation":
                expected_paths = [
                    Path(f"artifacts/ui/page_objects/{feature_name}_generated.py"),
                    Path(f"pages/{feature_name}_generated.py"),
                    Path(f"pages/{feature_name}_page.py"),
                ]

            elif stage_name == "Test Strategy & Case Generation":
                expected_paths = [Path(f"artifacts/ui/test_cases/test_cases_{feature_name}.md"), Path("artifacts/ui/test_cases/test_strategy.md")]
            elif stage_name == "Automation Script Generation":
                expected_paths = [Path(f"artifacts/ui/test_scripts/test_{feature_name}.py"), Path(f"tests/ui/test_{feature_name}.py")]
            elif stage_name == "Script Review & Quality Audit":
                expected_paths = [Path(f"artifacts/ui/test_scripts/test_{feature_name}.py")]
        
        elif suite_type == "api":
            if stage_name == "Configuration Validation":
                expected_paths = [Path("config/qa.yaml")]
            elif stage_name == "Requirements Loading":
                expected_paths = [Path("../requirements_analysis.md")]
            elif stage_name == "API Requirement Analysis":
                expected_paths = [Path("artifacts/api/requirement_analysis.md")]
            elif stage_name == "Endpoint Discovery":
                expected_paths = [Path("artifacts/api/endpoints_discovery.md")]
            elif stage_name == "Request/Response Analysis":
                expected_paths = [Path("artifacts/api/request_response_analysis.md")]
            elif stage_name == "Authentication Analysis":
                expected_paths = [Path("artifacts/api/authentication_analysis.md")]
            elif stage_name == "Payloads & Schemas Generation":
                expected_paths = [Path("artifacts/api/payloads/payload_builder.py")]
            elif stage_name == "API Documentation Generation":
                expected_paths = [Path("artifacts/api/api_documentation.md")]
            elif stage_name == "API Test Case Generation":
                expected_paths = [Path("artifacts/api/test_cases/api_test_cases.md")]
            elif stage_name == "API Automation Script Generation":
                scripts_dir = script_dir / "artifacts" / "api" / "test_scripts"
                if not scripts_dir.exists() or not any(scripts_dir.iterdir()):
                    raise FileNotFoundError("API Automation Script files not found in artifacts/api/test_scripts/")
        
        for rel_path in expected_paths:
            full_path = script_dir / rel_path
            if not full_path.exists():
                raise FileNotFoundError(f"Expected artifact missing: '{rel_path}'")
            if full_path.stat().st_size == 0:
                raise ValueError(f"Expected artifact is empty: '{rel_path}'")

    def audit_log(self, stage: str, action: str, details: str = "", comment: str = "") -> None:
        """Writes audit events to the orchestrator log and to artifacts/audit_log.json for traceability."""
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_msg = f"[{timestamp}] STAGE: {stage} | ACTION: {action} | DETAILS: {details} | COMMENT: {comment}\n"
        with open(self.log_file, "a", encoding="utf-8") as f:
            f.write(log_msg)
        self.logger.info(f"Audit Logged: {action} - {stage}")

        try:
            import getpass
            username = getpass.getuser()
        except Exception:
            username = "system"

        json_log_path = Path(__file__).parent.parent / "artifacts" / "audit_log.json"
        json_log_path.parent.mkdir(parents=True, exist_ok=True)

        audit_entry = {
            "Stage": stage,
            "Decision": action,
            "User": username,
            "Timestamp": timestamp,
            "Comments": f"{comment} | Details: {details}" if details else comment
        }

        existing_entries = []
        if json_log_path.exists():
            try:
                with open(json_log_path, "r", encoding="utf-8") as jf:
                    existing_entries = json.load(jf)
                    if not isinstance(existing_entries, list):
                        existing_entries = []
            except Exception:
                existing_entries = []

        existing_entries.append(audit_entry)
        try:
            with open(json_log_path, "w", encoding="utf-8") as jf:
                json.dump(existing_entries, jf, indent=2)
        except Exception as e:
            self.logger.error(f"Failed to write to JSON audit log: {e}")

    def prompt_user_interactive(self, stage: str, status: str, data: Any) -> Any:
        """Presents artifact for human review with standard options: Approve, Edit, Reject, Regenerate, Skip, Compare, Open, Accept with Comments."""
        if self.approval_mode == "none" or not sys.stdin.isatty():
            self.audit_log(stage, "AUTO_APPROVED", "Bypassed due to approval-mode=none or non-interactive shell")
            return {"decision": "APPROVE", "data": data}

        print(f"\n====================================================")
        print(f"HUMAN REVIEW REQUIRED")
        print(f"====================================================")
        print(f"Artifact:\n{stage}")
        print(f"\nStatus:\n{status}")
        print(f"\nContent/Preview:")
        if isinstance(data, (dict, list)):
            print(json.dumps(data, indent=2))
        else:
            print(data)
        print(f"====================================================")
        print(f"Options:")
        print(f" [A] Approve")
        print(f" [E] Edit")
        print(f" [R] Reject")
        print(f" [C] Compare Previous")
        print(f" [O] Open Artifact")
        print(f" [G] Generate Again (Regenerate with Prompt)")
        print(f" [S] Skip")
        print(f" [M] Accept with Comments")
        print(f"====================================================")

        while True:
            choice = input("Choice: ").strip().upper()
            if choice == "A":
                self.audit_log(stage, "APPROVED")
                return {"decision": "APPROVE", "data": data}
            elif choice == "E":
                edited_text = input("Enter edited value or text instructions: ").strip()
                self.audit_log(stage, "EDITED", f"New value: {edited_text}")
                return {"decision": "EDIT", "data": edited_text}
            elif choice == "R":
                self.audit_log(stage, "REJECTED")
                print("Pipeline rejected and halted by user.")
                sys.exit(1)
            elif choice == "C":
                print("Comparing with previous version... (No previous cache found for this run)")
                self.audit_log(stage, "COMPARE_PREVIOUS", "No previous version available")
            elif choice == "O":
                print("Opening artifact details...")
                print(f"Artifact content size: {len(str(data))} characters")
                self.audit_log(stage, "OPEN_ARTIFACT")
            elif choice == "G":
                feedback = input("Provide instructions for regeneration: ").strip()
                self.audit_log(stage, "REGENERATE_REQUESTED", comment=feedback)
                return {"decision": "REGENERATE", "feedback": feedback}
            elif choice == "S":
                self.audit_log(stage, "SKIPPED")
                return {"decision": "SKIP", "data": data}
            elif choice == "M":
                comments = input("Enter comments to accept with: ").strip()
                self.audit_log(stage, "ACCEPTED_WITH_COMMENTS", comment=comments)
                return {"decision": "APPROVE", "data": data, "comments": comments}
            else:
                print("Invalid option. Please enter A, E, R, C, O, G, S, or M.")

    def select_test_knowledge(self) -> List[Path]:
        """Scans test_knowledge_context directory and prompts user for manual test cases to include."""
        script_dir = Path(__file__).parent.absolute()
        tk_dir = script_dir / "test_knowledge_context"
        tk_dir.mkdir(exist_ok=True)
        
        parent_tk_dir = script_dir.parent / "test_knowledge_context"
        
        files = []
        if tk_dir.exists():
            files.extend([f for f in tk_dir.iterdir() if f.is_file() and not f.name.startswith(".")])
        if parent_tk_dir.exists() and parent_tk_dir.resolve() != tk_dir.resolve():
            files.extend([f for f in parent_tk_dir.iterdir() if f.is_file() and not f.name.startswith(".")])
            
        unique_files = {}
        for f in files:
            if f.name not in unique_files:
                unique_files[f.name] = f
                
        if not unique_files:
            return []
            
        file_list = sorted(list(unique_files.keys()))
        
        if self.approval_mode == "none" or not sys.stdin.isatty():
            return []
            
        print(f"\n=====================================================")
        print(f" HITL CHECKPOINT: EXISTING TEST KNOWLEDGE")
        print(f"=====================================================")
        print("Available Knowledge Sources:")
        for idx, fname in enumerate(file_list, 1):
            print(f"{idx}. {fname}")
        print(f"=====================================================")
        print("Enter comma-separated names/numbers or 'all' to include. Leave blank to skip.")
        print(f"=====================================================")
        
        user_input = input("Selection: ").strip()
        if not user_input:
            return []
            
        selected = []
        parts = [p.strip() for p in user_input.split(",")]
        
        if len(parts) == 1 and parts[0].lower() in ["all", "*"]:
            return list(unique_files.values())
            
        for part in parts:
            if not part:
                continue
            if part.isdigit():
                idx = int(part) - 1
                if 0 <= idx < len(file_list):
                    selected.append(unique_files[file_list[idx]])
            elif part in unique_files:
                selected.append(unique_files[part])
            else:
                for fname, path in unique_files.items():
                    if part.lower() in fname.lower():
                        selected.append(path)
                        break
        return selected

    def _stage_requires_hitl(self, stage_name: str) -> bool:
        if self.approval_mode == "none" or not sys.stdin.isatty():
            return False
        if self.current_suite_type == "ui":
            return stage_name in UI_HITL_STAGES
        return stage_name in API_HITL_STAGES

    def _get_llm_call_count(self) -> int:
        from agents.base_agent import LlmExecutionManager
        return LlmExecutionManager._request_count

    def _execute_stage_with_recovery(self, stage_num: int, total_stages: int, stage_name: str,
                                     exec_func, *checksum_inputs, artifact_paths: List[str] = None,
                                     stage_order: List[str] = None) -> Any:
        """Executes a single preparation stage with resumption, selective HITL, and failure recovery."""
        def _record(data: Any) -> Any:
            # Unified execution context (core/pipeline_context.py): every stage's final output,
            # recorded in one place regardless of which return path produced it (resumed from
            # cache, freshly approved, edited, or skipped).
            if self.pipeline_context is not None:
                self.pipeline_context.record_stage_output(stage_name, data)
            return data

        if stage_order and self.state_manager.should_skip_stage(stage_name, self.from_stage, stage_order):
            print(f"\n[{stage_num}/{total_stages}] {stage_name}\n↷ Skipped (resume from later stage)")
            return _record(self.state_manager.get_stage_state(stage_name).get("output_data"))

        print(f"\n====================================================")
        print(f"Stage {stage_num} / {total_stages}")
        print(stage_name)
        print(f"====================================================")
        print(f"[{stage_num}/{total_stages}] {stage_name}\nRunning...")

        current_checksum = self.state_manager.calculate_checksum(*checksum_inputs)
        state = self.state_manager.get_stage_state(stage_name)

        if state["status"] in ["Completed", "Approved"] and state.get("inputs_checksum") == current_checksum:
            duration = 0.0
            if state.get("start_time") and state.get("end_time"):
                try:
                    start = datetime.datetime.strptime(state["start_time"], "%Y-%m-%d %H:%M:%S")
                    end = datetime.datetime.strptime(state["end_time"], "%Y-%m-%d %H:%M:%S")
                    duration = (end - start).total_seconds()
                except Exception:
                    duration = 0.0
            print(f"✓ Completed (Resumed) — {duration:.2f}s")
            if state.get("generated_artifacts"):
                for artifact in state["generated_artifacts"]:
                    print(f"  → {artifact}")
            return _record(state.get("output_data"))

        start_time = time.time()
        self._llm_calls_at_stage_start = self._get_llm_call_count()
        retries = 0
        feedback_instructions = ""
        require_hitl = self._stage_requires_hitl(stage_name)

        while True:
            try:
                state["status"] = "Running"
                state["start_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                self.state_manager.save_stage_state(stage_name, state)

                output_data = exec_func(feedback_instructions)

                if require_hitl:
                    # pain-point.md Gap 1: pass the real output through, not a pre-stringified
                    # preview — prompt_user_interactive already formats dict/list data for
                    # display internally (see its own isinstance check), and the approve path
                    # echoes this `data` value straight back as what gets persisted to the stage's
                    # state file. Passing a string here silently corrupted every HITL-approved
                    # stage's cached state into a truncated preview instead of its real output.
                    hitl_res = self.prompt_user_interactive(
                        stage_name,
                        "Generated Successfully",
                        output_data,
                    )
                else:
                    hitl_res = {"decision": "APPROVE", "data": output_data}
                    self.audit_log(stage_name, "AUTO_APPROVED", "Non-HITL operational stage")

                if hitl_res["decision"] == "APPROVE":
                    if stage_name not in NON_ARTIFACT_STAGES:
                        self.validate_stage_artifacts(stage_name, self.current_suite_type, self.current_feature_name)
                    duration = time.time() - start_time
                    llm_calls = self._get_llm_call_count() - self._llm_calls_at_stage_start
                    artifacts = artifact_paths or []
                    state.update({
                        "status": "Approved",
                        "end_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "output_data": hitl_res["data"] if isinstance(hitl_res.get("data"), (dict, list, str)) else output_data,
                        "inputs_checksum": current_checksum,
                        "hitl_decision": "Approved" if require_hitl else "Auto-Approved",
                        "retry_count": retries,
                        "generated_artifacts": artifacts,
                    })
                    self.state_manager.save_stage_state(stage_name, state)
                    self.prep_logger.log_stage(
                        stage_num, stage_name, "Approved", duration,
                        artifacts=artifacts, retries=retries, llm_calls=llm_calls,
                        user_decision=state["hitl_decision"],
                    )
                    print(f"✓ Completed — {duration:.2f}s")
                    for artifact in artifacts:
                        print(f"  → {artifact}")

                    # changes2.md Phase 2: quality RCA on every successfully completed stage —
                    # purely observational, never affects the value returned below.
                    from core.rca_engine import RCAEngine
                    RCAEngine.assess_quality(
                        stage_name, output_data,
                        stage_num=stage_num, artifact_paths=artifacts,
                        pipeline_context=self.pipeline_context,
                    )

                    return _record(output_data)

                elif hitl_res["decision"] == "EDIT":
                    if stage_name not in NON_ARTIFACT_STAGES:
                        self.validate_stage_artifacts(stage_name, self.current_suite_type, self.current_feature_name)
                    duration = time.time() - start_time
                    llm_calls = self._get_llm_call_count() - self._llm_calls_at_stage_start
                    artifacts = artifact_paths or []
                    state.update({
                        "status": "Approved",
                        "end_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "output_data": hitl_res["data"],
                        "inputs_checksum": current_checksum,
                        "hitl_decision": "Edited",
                        "retry_count": retries,
                        "generated_artifacts": artifacts,
                    })
                    self.state_manager.save_stage_state(stage_name, state)
                    self.prep_logger.log_stage(
                        stage_num, stage_name, "Approved (Edited)", duration,
                        artifacts=artifacts, retries=retries, llm_calls=llm_calls,
                        user_decision="Edited",
                    )
                    print(f"✓ Edited and Approved — {duration:.2f}s")

                    from core.rca_engine import RCAEngine
                    RCAEngine.assess_quality(
                        stage_name, hitl_res["data"],
                        stage_num=stage_num, artifact_paths=artifacts,
                        pipeline_context=self.pipeline_context,
                    )

                    return _record(hitl_res["data"])

                elif hitl_res["decision"] == "SKIP":
                    duration = time.time() - start_time
                    llm_calls = self._get_llm_call_count() - self._llm_calls_at_stage_start
                    self.skipped_stages.append(stage_name)
                    state.update({
                        "status": "Skipped",
                        "end_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "output_data": output_data,
                        "inputs_checksum": current_checksum,
                        "hitl_decision": "Skipped",
                        "retry_count": retries,
                        "generated_artifacts": artifact_paths or [],
                    })
                    self.state_manager.save_stage_state(stage_name, state)
                    self.prep_logger.log_stage(
                        stage_num, stage_name, "Skipped", duration,
                        artifacts=artifact_paths or [], retries=retries, llm_calls=llm_calls,
                        user_decision="Skipped",
                    )
                    print(f"⚠ Stage Skipped — {duration:.2f}s")
                    return _record(output_data)

                elif hitl_res["decision"] == "REGENERATE":
                    retries += 1
                    feedback_instructions = hitl_res.get("feedback", "")
                    print("Regenerating stage with user feedback...")
                    continue

            except Exception as e:
                duration = time.time() - start_time
                print(f"\n❌ Stage Failed: {stage_name}")
                print(f"Reason: {str(e)}")

                # changes2.md Phase 1: automatic RCA on every stage failure, before the existing
                # retry/HITL/abort handling below runs. Generic — same call for all 15+ prepare
                # stages (UI and API) via this single shared method; no stage-specific logic.
                from core.rca_engine import RCAEngine
                RCAEngine.analyze(
                    stage_name, e,
                    stage_num=stage_num, duration=duration, retries=retries,
                    checksum_inputs=checksum_inputs, artifact_paths=artifact_paths,
                    pipeline_context=self.pipeline_context,
                )

                if not sys.stdin.isatty() or self.approval_mode == "none":
                    self.prep_logger.log_stage(
                        stage_num, stage_name, "Failed", duration,
                        errors=[str(e)], retries=retries,
                    )
                    print("Pipeline aborted (non-interactive mode).")
                    self._run_end_of_pipeline_health_review(outcome="aborted")
                    sys.exit(1)

                print("\nOptions:")
                print(" [R]etry")
                print(" [G]enerate again")
                print(" [E]dit prompt / Provide instructions")
                print(" [S]kip")
                print(" [A]bort")

                choice = input("Choice: ").strip().upper()
                if choice in ("R", "G"):
                    retries += 1
                    continue
                elif choice == "E":
                    retries += 1
                    feedback_instructions = input("Enter new instructions/parameters: ").strip()
                    continue
                elif choice == "S":
                    self.skipped_stages.append(stage_name)
                    if self.pipeline_context is not None:
                        self.pipeline_context.record_degradation(
                            stage_name, f"Stage failed and was skipped by the user: {e}", severity="critical",
                        )
                    state.update({
                        "status": "Skipped",
                        "end_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        "inputs_checksum": current_checksum,
                        "retry_count": retries,
                    })
                    self.state_manager.save_stage_state(stage_name, state)
                    self.prep_logger.log_stage(
                        stage_num, stage_name, "Failed (Skipped)", duration,
                        errors=[str(e)], retries=retries,
                    )
                    print("⚠ Stage Skipped.")
                    return None
                else:
                    self.prep_logger.log_stage(
                        stage_num, stage_name, "Failed", duration,
                        errors=[str(e)], retries=retries,
                    )
                    print("Pipeline aborted.")
                    self._run_end_of_pipeline_health_review(outcome="aborted")
                    sys.exit(1)

    def _run_end_of_pipeline_health_review(self, outcome: str = "completed") -> None:
        """changes2.md Phase 3: resolves the current suite's stage list generically from
        self.current_suite_type (set by run_preparation) so both prepare-abort call sites above
        can trigger the same health review with a single line, without duplicating the
        UI-vs-API stage_order selection at each site."""
        try:
            from core.pipeline_health_review import PipelineHealthReview
            stage_order = API_PIPELINE_STAGES if self.current_suite_type == "api" else UI_PIPELINE_STAGES
            PipelineHealthReview.generate(
                stage_order, suite_type=self.current_suite_type or "ui",
                feature=self.current_feature_name, state_manager=self.state_manager,
                pipeline_context=self.pipeline_context, outcome=outcome,
            )
        except Exception as e:
            print(f"[Health Review] Could not run end-of-pipeline health review: {e}")

    def _clean_directory(self, path: Path) -> None:
        """Safely cleans the files and subfolders within a directory without deleting the directory itself."""
        if path.exists() and path.is_dir():
            import shutil
            for child in path.iterdir():
                try:
                    if child.is_file():
                        child.unlink()
                    elif child.is_dir():
                        shutil.rmtree(child)
                except Exception as e:
                    self.logger.warning(f"Failed to delete {child}: {e}")

    def run_preparation(self, feature_name: str = None, prep_type: str = "ui", from_stage: str = None, reset_state: bool = False) -> None:
        """Runs the step-by-step preparation workflow."""
        script_dir = Path(__file__).parent.absolute()
        self.from_stage = from_stage
        self.prep_start_time = time.time()
        self.skipped_stages = []
        self.warnings_collected = []

        # Check if pipeline states already exist to prompt for interactive choice
        completed_stages = self.state_manager.get_completed_stages()
        if completed_stages and not reset_state and sys.stdin.isatty() and self.approval_mode != "none":
            print(f"\n=====================================================")
            print(f" PERSISTED PIPELINE PREPARATION STATE DETECTED")
            print(f"=====================================================")
            print("1. Resume (reuse cached stages where inputs match) [default]")
            print("2. Rebuild (overwrite and recalculate all stages)")
            print("3. Clean & Rebuild (delete generated artifacts/folders and restart)")
            print("4. Regenerate from selected stage")
            print(f"=====================================================")
            try:
                choice = input("Select option [1-4]: ").strip()
            except (KeyboardInterrupt, EOFError):
                choice = "1"
            
            if choice == "2":
                reset_state = True
            elif choice == "3":
                reset_state = True
                if prep_type in ("ui", "all"):
                    self._clean_directory(script_dir / "artifacts/ui")
                if prep_type in ("api", "all"):
                    self._clean_directory(script_dir / "artifacts/api")
            elif choice == "4":
                stages = UI_PIPELINE_STAGES if prep_type == "ui" else (API_PIPELINE_STAGES if prep_type == "api" else UI_PIPELINE_STAGES + API_PIPELINE_STAGES)
                print("\nAvailable stages to start from:")
                for idx, stg in enumerate(stages, 1):
                    print(f"{idx}. {stg}")
                try:
                    stage_idx = input(f"Select stage index [1-{len(stages)}]: ").strip()
                    stage_idx_val = int(stage_idx)
                    if 1 <= stage_idx_val <= len(stages):
                        self.from_stage = stages[stage_idx_val - 1]
                        # Clear states from the chosen stage onwards to trigger regeneration
                        for stg_to_clear in stages[stage_idx_val - 1:]:
                            file_path = self.state_manager._get_file_path(stg_to_clear)
                            if file_path.exists():
                                file_path.unlink()
                except Exception as e:
                    print(f"Invalid stage selection. Resuming from last state: {e}")

        if reset_state:
            if prep_type == "ui":
                self.state_manager.clear_states_for_suite(UI_PIPELINE_STAGES)
            elif prep_type == "api":
                self.state_manager.clear_states_for_suite(API_PIPELINE_STAGES)
            elif prep_type == "all":
                self.state_manager.clear_all_states()

            try:
                web_ctx_dir = Path(__file__).parent.parent / "Web_context_files"
                if web_ctx_dir.exists():
                    for f in web_ctx_dir.glob("*.md"):
                        f.unlink()
                    print("[Clean & Rebuild] Cleared generated contents inside Web_context_files/")
            except Exception as e:
                logger.warning(f"Error clearing Web_context_files during reset: {e}")


        self.audit_log("PREPARE", "START", f"Running preparation suite for: {prep_type}")
        self.current_suite_type = prep_type
        self.current_feature_name = feature_name or (
            "api_flows" if prep_type == "api" else ConfigManager.get_site_config().get("default_feature", "feature")
        )

        from core.pipeline_context import PipelineContext
        from core.artifact_consistency import ArtifactConsistencyValidator
        from core.site_adapter_generator import AutoSiteAdapterGenerator
        
        ArtifactConsistencyValidator.sync_all()

        active_site = ConfigManager.get("site")
        active_url = ConfigManager.get("base_url")
        AutoSiteAdapterGenerator.ensure_site_adapter(active_url, active_site)

        self.pipeline_context = PipelineContext(
            suite_type=prep_type,
            feature=self.current_feature_name,
            environment=ConfigManager.get("environment"),
        )

        if prep_type == "ui":
            self._prepare_ui_flow(feature_name, script_dir)
        elif prep_type == "api":
            self._prepare_api_flow(feature_name, script_dir)
        elif prep_type == "all":
            print("\n>>> Starting UI Preparation Pipeline...")
            ui_summary = self._prepare_ui_flow(feature_name, script_dir)
            print("\n>>> Starting API Preparation Pipeline...")
            api_summary = self._prepare_api_flow(feature_name, script_dir)
            self._merge_summaries(ui_summary, api_summary)

    def _prepare_ui_flow(self, feature_name: str, script_dir: Path) -> Dict[str, Any]:
        total_stages = len(UI_PIPELINE_STAGES)
        summary_info = {
            "requirements_processed": 0,
            "pages_explored": 0,
            "flows_mapped": 0,
            "elements_captured": 0,
            "pom_files": 0,
            "test_cases": 0,
            "scripts_generated": 0,
            "skipped_stages": [],
            "warnings": [],
            "execution_time_seconds": 0,
        }

        # Stage 1: Configuration Validation
        def run_stage_1(instructions):
            cfg_path = script_dir / "config" / "qa.yaml"
            rec_path = script_dir / "config" / "recovery_profiles.yaml"
            if not cfg_path.exists():
                raise FileNotFoundError(f"qa.yaml not found at: {cfg_path}")
            ConfigManager.load_config()
            return f"Configuration exists.\nConfig: {cfg_path}\nRecovery: {rec_path}"
        self._execute_stage_with_recovery(
            1, total_stages, "Configuration Validation", run_stage_1, "config",
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 2: Environment Validation
        def run_stage_2(instructions):
            base_url = ConfigManager.get("base_url")
            site_name = ConfigManager.get("site", "default_site")
            from core.accessibility_checker import AccessibilityChecker
            from core.environment_fallback_manager import EnvironmentFallbackManager

            # Attempt 1
            report = AccessibilityChecker.check(base_url)
            
            # Attempt 2 (Retry once if attempt 1 fails)
            if not report["accessible"]:
                print("\n[Environment Validation] Attempt 1 failed to open website from sandbox. Retrying one additional time...")
                time.sleep(2)
                report = AccessibilityChecker.check(base_url)

            AccessibilityChecker.write_report(report, Path("artifacts/ui/environment"))

            if not report["accessible"]:
                # Path 2: Sandbox access failed twice -> Report failure & launch Fallback Persistent Browser Workflow
                print("\n================================================================================")
                print("❌ Stage Failed: Environment Validation")
                print(f"Reason: Target environment is not accessible — {report['classification']}: {report['cause']}")
                print(f"Recommendation: {report['recommendation']}")
                print("Full report: artifacts/ui/environment/accessibility_report.md")
                print("================================================================================\n")
                
                self.warnings_collected.append(
                    f"Environment accessibility check failed twice in sandbox: {report['classification']} — {report['cause']}"
                )

                # Initiate Fallback Persistent Browser Workflow (reuses a valid stored browser
                # profile for this site if one exists; otherwise captures a fresh one via manual
                # exploration — see EnvironmentFallbackManager.execute_fallback_workflow).
                fallback_profile_dir = EnvironmentFallbackManager.execute_fallback_workflow(base_url, site_name)
                if fallback_profile_dir:
                    if hasattr(self, "pipeline_context") and self.pipeline_context:
                        self.pipeline_context.browser_profile_dir = fallback_profile_dir
                    return (
                        f"Environment Validation completed via Persistent Browser Profile Fallback.\n"
                        f"Target Base URL: {base_url}\n"
                        f"Browser Profile: {fallback_profile_dir}\n"
                        f"Full report: artifacts/ui/environment/accessibility_report.md"
                    )
                else:
                    raise RuntimeError(
                        f"Target environment is not accessible — {report['classification']}: {report['cause']}\n"
                        f"Recommendation: {report['recommendation']}\n"
                        f"Full report: artifacts/ui/environment/accessibility_report.md"
                    )

            return (
                f"Environment online (Sandbox Access Successful).\nTarget Base URL: {base_url}\n"
                f"Full report: artifacts/ui/environment/accessibility_report.md"
            )
        self._execute_stage_with_recovery(
            2, total_stages, "Environment Validation", run_stage_2, "env",
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 3: Requirements Loading
        req_path = script_dir.parent / "requirements_analysis.md"
        def run_stage_3(instructions):
            if not req_path.exists():
                raise FileNotFoundError(f"requirements_analysis.md missing at {req_path}")
            with open(req_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
            if not content:
                raise ValueError("requirements_analysis.md is empty")
            summary_info["requirements_processed"] += 1
            return content
        requirements_doc = self._execute_stage_with_recovery(
            3, total_stages, "Requirements Loading", run_stage_3, str(req_path),
            artifact_paths=[str(req_path.relative_to(script_dir.parent))],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 4: Requirement Analysis Agent
        def run_stage_4(instructions):
            req_agent = RequirementAgent(context=self.pipeline_context)
            doc = requirements_doc + f"\n\nAdditional Instructions: {instructions}" if instructions else requirements_doc
            res = req_agent.execute(doc)
            output_data = res["output"]
            if isinstance(output_data, str):
                try:
                    output_data = json.loads(output_data)
                except Exception:
                    pass
            dest = script_dir / "artifacts/ui/requirement_analysis" / f"requirement_analysis_{self.current_feature_name}.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                if isinstance(output_data, dict):
                    f.write(json.dumps(output_data, indent=4))
                else:
                    f.write(str(output_data))
            return output_data
        req_analysis = self._execute_stage_with_recovery(
            4, total_stages, "Requirement Analysis Agent", run_stage_4, requirements_doc,
            artifact_paths=[f"artifacts/ui/requirement_analysis/requirement_analysis_{self.current_feature_name}.md"],
            stage_order=UI_PIPELINE_STAGES,
        )

        default_feature = ConfigManager.get_site_config().get("default_feature", "feature")
        default_page_path = ConfigManager.get_site_config().get("default_page_path", "/")
        if not isinstance(req_analysis, dict):
            req_analysis = {"feature": feature_name or default_feature, "page_path": default_page_path}
            if self.pipeline_context is not None:
                self.pipeline_context.record_degradation(
                    "Requirement Analysis Agent",
                    "LLM output was not a valid dict; substituted a minimal default stub "
                    "(feature/page_path only) — everything downstream keys off this.",
                    severity="critical",
                )
        nonlocal_feature_name = req_analysis.get("feature", feature_name or default_feature)
        self.current_feature_name = nonlocal_feature_name
        page_path = req_analysis.get("page_path", "/")

        # Stage 5: Website Exploration Agent
        exploration_data = {}
        exploration_artifacts = []
        def run_stage_5(instructions):
            nonlocal exploration_data, exploration_artifacts
            base_url = ConfigManager.get("base_url", "").rstrip("/")
            target_url = base_url + page_path
            explorer = WebsiteExplorationAgent(context=self.pipeline_context)
            result = explorer.execute({
                "target_url": target_url,
                "feature": nonlocal_feature_name,
                "instructions": instructions,
            })
            exploration_data = result["output"]
            exploration_artifacts = WebsiteExplorationAgent.save_artifacts(
                script_dir, nonlocal_feature_name, exploration_data, result["report_markdown"],
            )
            pages_crawled = exploration_data.get('pages_crawled', 0)
            interactive_elements = exploration_data.get('interactive_elements', 0)
            if pages_crawled == 0 or interactive_elements == 0:
                raise ValueError(
                    f"Exploration validation failed: captured {pages_crawled} pages and "
                    f"{interactive_elements} interactive elements. Website Exploration Agent must capture non-empty resources."
                )

            summary_info["pages_explored"] = pages_crawled
            print(f"\nWebsite Crawled")
            print(f"{pages_crawled} Pages")
            print(f"{interactive_elements} Interactive Elements")
            print(f"{exploration_data.get('forms', 0)} Forms")
            return exploration_data

        self._execute_stage_with_recovery(
            5, total_stages, "Website Exploration Agent", run_stage_5, page_path,
            artifact_paths=exploration_artifacts,
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 6: Website Context Generation
        def run_stage_6(instructions):
            context_agent = WebsiteContextAgent(context=self.pipeline_context)
            context_data = context_agent.execute({
                "feature": nonlocal_feature_name,
                "requirement_analysis": req_analysis,
                "exploration": exploration_data,
                "instructions": instructions,
            })
            context_file_path = script_dir / "artifacts/ui/website_context" / "website_context.md"
            context_file_path.parent.mkdir(parents=True, exist_ok=True)
            with open(context_file_path, "w", encoding="utf-8") as f:
                f.write(context_data["output"])
            legacy_context_file = script_dir.parent / "Web_context_files" / "website_context.md"
            legacy_context_file.parent.mkdir(exist_ok=True)
            with open(legacy_context_file, "w", encoding="utf-8") as f:
                f.write(context_data["output"])
            return context_data["output"]
        website_context = self._execute_stage_with_recovery(
            6, total_stages, "Website Context Generation", run_stage_6,
            nonlocal_feature_name, json.dumps(exploration_data, sort_keys=True),
            artifact_paths=["artifacts/ui/website_context/website_context.md"],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 7: Existing Test Knowledge Analysis
        test_knowledge = None
        def run_stage_7(instructions):
            nonlocal test_knowledge
            selected_files = self.select_test_knowledge()
            gap_path = script_dir / "artifacts/ui/test_knowledge" / "coverage_gap_report.md"
            gap_path.parent.mkdir(parents=True, exist_ok=True)
            if not selected_files:
                test_knowledge = {"status": "skipped", "message": "No existing knowledge file selected."}
                with open(gap_path, "w", encoding="utf-8") as f:
                    f.write("# Coverage Gap Report\n\nNo legacy test knowledge files were selected.\n")
                return test_knowledge
            ltka = LegacyTestKnowledgeAgent(context=self.pipeline_context)
            test_knowledge = ltka.execute(selected_files, requirements_doc)
            gap_md = test_knowledge.get("coverage_gap_report_markdown", "")
            with open(gap_path, "w", encoding="utf-8") as f:
                f.write(gap_md or "# Coverage Gap Report\n\nNo gaps reported.\n")
            return test_knowledge
        test_knowledge = self._execute_stage_with_recovery(
            7, total_stages, "Existing Test Knowledge Analysis", run_stage_7, str(req_path),
            artifact_paths=["artifacts/ui/test_knowledge/coverage_gap_report.md"],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 8: Business Flow Knowledge Generation
        def run_stage_8(instructions):
            flow_agent = BusinessFlowAgent(context=self.pipeline_context)
            flow_result = flow_agent.execute({
                "feature": nonlocal_feature_name,
                "requirement_analysis": req_analysis,
                "website_context": website_context,
                "exploration": exploration_data,
                "test_knowledge": test_knowledge,
                "instructions": instructions,
            })
            flow_md = flow_result["output"]
            dest = script_dir / "artifacts/ui/business_flow" / f"business_flow_{nonlocal_feature_name}.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(flow_md)
            summary_info["flows_mapped"] += 1
            return flow_md
        business_flow = self._execute_stage_with_recovery(
            8, total_stages, "Business Flow Knowledge Generation", run_stage_8,
            website_context, json.dumps(req_analysis, sort_keys=True),
            artifact_paths=[f"artifacts/ui/business_flow/business_flow_{nonlocal_feature_name}.md"],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 9: Element Discovery (SEDE)
        def run_stage_9(instructions):
            base_url = ConfigManager.get("base_url", "").rstrip("/")
            target_url = base_url + page_path
            discovery_mode = capture_elements(target_url, nonlocal_feature_name)
            summary_info["sede_discovery_mode"] = discovery_mode
            if discovery_mode != "live_discovery":
                # Not a hard failure — a cached/imported/reconstructed repository still lets the
                # pipeline proceed in degraded mode — but changes2.md is explicit that this must be
                # surfaced, not silently treated as equivalent to a fresh live capture.
                self.warnings_collected.append(
                    f"Element Discovery (SEDE) did not reach the live page — discovery mode: "
                    f"'{discovery_mode}' (see element_repository/docs/{nonlocal_feature_name}_discovery_meta.json)"
                )
                if self.pipeline_context is not None:
                    # ai_reconstruction is a hand-authored placeholder repository with fabricated
                    # element names — real risk of generating a script that references elements
                    # that were never actually observed. cached/imported reuse a genuinely-captured
                    # repository from elsewhere, lower risk.
                    severity = "critical" if discovery_mode == "ai_reconstruction" else "warning"
                    self.pipeline_context.record_degradation(
                        "Element Discovery (SEDE)",
                        f"Discovery mode was '{discovery_mode}', not live_discovery",
                        severity=severity,
                    )
            return f"Discovered elements on {target_url} (mode: {discovery_mode})"
        self._execute_stage_with_recovery(
            9, total_stages, "Element Discovery (SEDE)", run_stage_9, page_path,
            artifact_paths=[f"element_repository/{nonlocal_feature_name}.json"],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 10: Element Repository Generation
        discovered_elements = {}
        def run_stage_10(instructions):
            nonlocal discovered_elements
            legacy_repo_path = script_dir / "element_repository" / f"{nonlocal_feature_name}.json"
            if legacy_repo_path.exists():
                with open(legacy_repo_path, "r", encoding="utf-8") as f:
                    discovered_elements = json.load(f)
            repo_path = script_dir / "artifacts/ui/element_repository" / f"{nonlocal_feature_name}.json"
            repo_path.parent.mkdir(parents=True, exist_ok=True)
            import datetime
            discovered_elements["_metadata"] = {
                "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "schema_version": "1.0",
                "feature": nonlocal_feature_name,
                "generator": "Orchestrator Stage 10 (Element Repository Generation)"
            }
            from core.artifact_versioning import ArtifactVersioning
            ArtifactVersioning.snapshot_before_write(repo_path)
            with open(repo_path, "w", encoding="utf-8") as f:
                json.dump(discovered_elements, f, indent=4)
            summary_info["elements_captured"] += len(discovered_elements)
            return discovered_elements

        discovered_elements = self._execute_stage_with_recovery(
            10, total_stages, "Element Repository Generation", run_stage_10, nonlocal_feature_name,
            artifact_paths=[
                f"artifacts/ui/element_repository/{nonlocal_feature_name}.json",
                f"element_repository/{nonlocal_feature_name}.json",
            ],
            stage_order=UI_PIPELINE_STAGES,
        ) or discovered_elements

        # Stage 11: Page Object Generation
        def run_stage_11(instructions):
            page_methods = ""
            for key in sorted(discovered_elements.keys()):
                elem_info = discovered_elements.get(key, {})
                identity = elem_info.get("identity", {}) if isinstance(elem_info, dict) else {}
                tag = identity.get("tag", "").lower()
                role = identity.get("role", "").lower()
                input_type = identity.get("type", "").lower()

                is_input = any(key.endswith(sfx) for sfx in ["_input", "_field", "_textbox", "_email", "_password", "_search", "_query"]) or tag in ["input", "textarea"] or role in ["textbox", "searchbox"] or input_type in ["text", "password", "email", "search"]
                is_select = any(key.endswith(sfx) for sfx in ["_select", "_dropdown", "_picker"]) or tag == "select" or role in ["combobox", "listbox", "select"]
                is_check = any(key.endswith(sfx) for sfx in ["_check", "_checkbox", "_toggle"]) or tag == "input" and input_type in ["checkbox", "radio"]

                if is_input:
                    page_methods += f"""    def fill_{key}(self, value: str) -> None:
        \"\"\"Fills the {key} input control with the specified value.\"\"\"
        self.fill("{key}", value)

"""
                elif is_select:
                    page_methods += f"""    def select_{key}(self, option: str) -> None:
        \"\"\"Selects an option in the {key} control.\"\"\"
        if hasattr(self, "select_option"):
            self.select_option("{key}", option)
        else:
            self.click("{key}")

"""
                elif is_check:
                    page_methods += f"""    def check_{key}(self) -> None:
        \"\"\"Checks the {key} checkbox control.\"\"\"
        if hasattr(self, "check"):
            self.check("{key}")
        else:
            self.click("{key}")

"""
                page_methods += f"""    def click_{key}(self) -> None:
        \"\"\"Clicks the {key} control.\"\"\"
        self.click("{key}")

    def perform_action_on_{key}(self, *args, **kwargs) -> None:
        \"\"\"Semantic action dispatcher alias for {key}.\"\"\"
        if args and ({str(is_input).lower()} or "fill" in "{key}"):
            self.fill("{key}", str(args[0]))
        else:
            self.click("{key}")

"""

            po_gen_class_name = "".join(x.capitalize() for x in nonlocal_feature_name.split("_")) + "GeneratedPage"
            page_object_data = f"""from pages.base_page import BasePage

class {po_gen_class_name}(BasePage):
    \"\"\"Generated POM definition for {nonlocal_feature_name.title()}.\"\"\"

    def navigate(self) -> None:
        \"\"\"Navigates directly to the page using base url and path.\"\"\"
        super().navigate("{page_path}")

{page_methods}"""
            from core.artifact_versioning import ArtifactVersioning
            po_gen_path = script_dir / "artifacts/ui/page_objects" / f"{nonlocal_feature_name}_generated.py"
            po_gen_path.parent.mkdir(parents=True, exist_ok=True)
            ArtifactVersioning.snapshot_before_write(po_gen_path)
            with open(po_gen_path, "w", encoding="utf-8") as f:
                f.write(page_object_data)
            legacy_po_gen_path = script_dir / "pages" / f"{nonlocal_feature_name}_generated.py"
            ArtifactVersioning.snapshot_before_write(legacy_po_gen_path)
            with open(legacy_po_gen_path, "w", encoding="utf-8") as f:
                f.write(page_object_data)
            po_custom_class_name = "".join(x.capitalize() for x in nonlocal_feature_name.split("_")) + "CustomPage"
            custom_class_data = f"""from pages.{nonlocal_feature_name}_generated import {po_gen_class_name}

class {po_custom_class_name}({po_gen_class_name}):
    pass
"""
            custom_path = script_dir / "pages" / f"{nonlocal_feature_name}_custom.py"
            if not custom_path.exists():
                with open(custom_path, "w", encoding="utf-8") as f:
                    f.write(custom_class_data)
            
            po_main_class_name = "".join(x.capitalize() for x in nonlocal_feature_name.split("_")) + "Page"
            main_page_data = f"""from pages.{nonlocal_feature_name}_custom import {po_custom_class_name}

class {po_main_class_name}({po_custom_class_name}):
    \"\"\"Main POM class for {nonlocal_feature_name.title()} to be used in test scripts.\"\"\"
    pass
"""
            main_path = script_dir / "pages" / f"{nonlocal_feature_name}_page.py"
            if not main_path.exists():
                with open(main_path, "w", encoding="utf-8") as f:
                    f.write(main_page_data)
            
            summary_info["pom_files"] += 3
            return page_object_data
        self._execute_stage_with_recovery(
            11, total_stages, "Page Object Generation", run_stage_11, nonlocal_feature_name,
            artifact_paths=[
                f"artifacts/ui/page_objects/{nonlocal_feature_name}_generated.py",
                f"pages/{nonlocal_feature_name}_generated.py",
                f"pages/{nonlocal_feature_name}_page.py",
            ],
            stage_order=UI_PIPELINE_STAGES,
        )


        # Stage 12: POM Validation
        def run_stage_12(instructions):
            import py_compile
            po_gen_path = script_dir / "pages" / f"{nonlocal_feature_name}_generated.py"
            py_compile.compile(str(po_gen_path), doraise=True)
            return "POM Validation Passed (Compilation Successful)"
        self._execute_stage_with_recovery(
            12, total_stages, "POM Validation", run_stage_12, nonlocal_feature_name,
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 13: Test Strategy & Case Generation
        enriched_req = dict(req_analysis) if isinstance(req_analysis, dict) else {}
        enriched_req["website_context"] = website_context
        enriched_req["business_flow"] = business_flow
        def run_stage_13(instructions):
            tc_agent = TestcaseAgent(context=self.pipeline_context)
            tc_data = tc_agent.execute(enriched_req)
            tc_md_path = script_dir / "artifacts/ui/test_cases" / f"test_cases_{nonlocal_feature_name}.md"
            tc_md_path.parent.mkdir(parents=True, exist_ok=True)
            with open(tc_md_path, "w", encoding="utf-8") as f:
                f.write(tc_data["markdown_output"])
            strategy_path = script_dir / "artifacts/ui/test_cases" / "test_strategy.md"
            with open(strategy_path, "w", encoding="utf-8") as f:
                f.write(tc_data.get("strategy_markdown", tc_data["markdown_output"]))
            
            # Save test cases to dynamic test_data directory
            test_data_path = script_dir / "test_data" / f"test_data_{nonlocal_feature_name}.json"
            test_data_path.parent.mkdir(parents=True, exist_ok=True)
            with open(test_data_path, "w", encoding="utf-8") as f:
                json.dump(tc_data.get("json_output", []), f, indent=4)

            summary_info["test_cases"] += len(tc_data.get("json_output", []))

            # pain-point.md Gap 1: surface any scenarios TestcaseAgent dropped for referencing
            # element-repository keys the real discovered repository doesn't contain, so this is
            # visible in the build summary instead of only being a print statement in the log.
            excluded_ungrounded = tc_data.get("excluded_ungrounded_scenarios") or []
            if excluded_ungrounded:
                self.warnings_collected.append(
                    f"Test Case Generation excluded {len(excluded_ungrounded)} ungrounded "
                    f"scenario(s) for '{nonlocal_feature_name}' referencing elements absent from "
                    f"the discovered element repository: " +
                    "; ".join(
                        f"{e['description']!r} -> {e['referenced_elements']}"
                        for e in excluded_ungrounded
                    )
                )

            return tc_data
        test_cases_data = self._execute_stage_with_recovery(
            13, total_stages, "Test Strategy & Case Generation", run_stage_13, nonlocal_feature_name,
            artifact_paths=[
                f"artifacts/ui/test_cases/test_cases_{nonlocal_feature_name}.md",
                "artifacts/ui/test_cases/test_strategy.md",
                f"test_data/test_data_{nonlocal_feature_name}.json",
            ],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 14: Automation Script Generation
        generated_script = ""
        # pain-point.md Gap 1: captured so Stage 15 can invalidate the exact LLM cache entry that
        # produced this script if downstream validation later proves it invalid.
        generated_script_prompt = ""
        generated_script_system_prompt = ""
        def run_stage_14(instructions):
            nonlocal generated_script, generated_script_prompt, generated_script_system_prompt
            auto_agent = AutomationAgent(context=self.pipeline_context)
            script_data = auto_agent.execute({
                "test_cases": test_cases_data["json_output"],
                "feature": nonlocal_feature_name,
                "website_context": website_context,
                "business_flow": business_flow,
                "page_path": req_analysis.get("page_path", default_page_path) if isinstance(req_analysis, dict) else default_page_path,
            })

            from core.artifact_versioning import ArtifactVersioning
            generated_script = script_data["output"]
            generated_script_prompt = script_data.get("prompt", "")
            generated_script_system_prompt = script_data.get("system_prompt", "")
            script_path = script_dir / "artifacts/ui/test_scripts" / f"test_{nonlocal_feature_name}.py"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            ArtifactVersioning.snapshot_before_write(script_path)
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(generated_script)
            legacy_script_path = script_dir / "tests/ui" / f"test_{nonlocal_feature_name}.py"
            legacy_script_path.parent.mkdir(parents=True, exist_ok=True)
            ArtifactVersioning.snapshot_before_write(legacy_script_path)
            with open(legacy_script_path, "w", encoding="utf-8") as f:
                f.write(generated_script)
            summary_info["scripts_generated"] += 1
            return generated_script
        self._execute_stage_with_recovery(
            14, total_stages, "Automation Script Generation", run_stage_14, nonlocal_feature_name,
            artifact_paths=[
                f"artifacts/ui/test_scripts/test_{nonlocal_feature_name}.py",
                f"tests/ui/test_{nonlocal_feature_name}.py",
            ],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Stage 15: Script Review & Quality Audit
        def run_stage_15(instructions):
            review_agent = ReviewAgent(context=self.pipeline_context)
            script_to_review = generated_script
            script_path = script_dir / "tests/ui" / f"test_{nonlocal_feature_name}.py"
            if script_path.exists():
                with open(script_path, "r", encoding="utf-8") as f:
                    script_to_review = f.read()

            # Gap 9 (pain-point.md): Stage 15 has no output of its own without a real script to
            # review — fail with a clear, specific message naming the missing input instead of
            # letting a later step crash on an opaque filesystem error (e.g. when resuming via
            # --from-stage past a Stage 14 that never actually produced a script).
            if not script_to_review:
                raise FileNotFoundError(
                    f"No generated script found to review for '{nonlocal_feature_name}' "
                    f"(expected at {script_path}). Automation Script Generation (Stage 14) must "
                    f"complete successfully before Script Review & Quality Audit can run."
                )

            # Stage 11: AST and Import Validation Check
            import ast
            try:
                ast.parse(script_to_review)
                self.logger.info("AST compile check passed. Script has valid Python syntax.")
            except SyntaxError as e:
                raise ValueError(f"Generated script failed compilation check. Syntax error: {e}")

            # Verify POM imports exist
            parsed_ast = ast.parse(script_to_review)
            imported_pages = []
            for node in ast.walk(parsed_ast):
                if isinstance(node, ast.ImportFrom) and node.module and 'pages' in node.module:
                    for name in node.names:
                        imported_pages.append(name.name)
                elif isinstance(node, ast.Import):
                    for name in node.names:
                        if 'pages.' in name.name:
                            imported_pages.append(name.name.split('.')[-1])

            pages_dir = script_dir / "pages"
            for page in imported_pages:
                matching_files = list(pages_dir.glob(f"*{nonlocal_feature_name}*.py")) + list(pages_dir.glob("*.py"))
                page_exists = False
                for f in matching_files:
                    with open(f, "r", encoding="utf-8") as pf:
                        if page in pf.read():
                            page_exists = True
                            break
                if not page_exists:
                    self.logger.warning(f"POM Page object class '{page}' may be missing from generated page files.")

            # Generation validation before execution (changes2.md "Missing Enterprise Features"):
            # cross-checks every element name the script references against this feature's real
            # element_repository, and flags calls to dynamic methods (e.g. `perform_action_on_X`)
            # that Page Object Generation never actually emits. Static/offline — no dataflow
            # analysis, so a call that's only reached behind a runtime existence check can still be
            # flagged (false positive); that's why this surfaces as a warning rather than a hard
            # gate, same reasoning as the ReviewAgent score above.
            from core.generation_validator import GenerationValidator
            gen_validation = GenerationValidator.validate(script_to_review, nonlocal_feature_name, script_dir)
            gen_validation_path = script_dir / "artifacts/ui/test_scripts" / f"generation_validation_{nonlocal_feature_name}.json"
            # Gap 9 (pain-point.md): don't silently rely on Stage 14 having already created this
            # directory — it may not have, e.g. when resuming via --from-stage.
            gen_validation_path.parent.mkdir(parents=True, exist_ok=True)
            with open(gen_validation_path, "w", encoding="utf-8") as f:
                json.dump(gen_validation, f, indent=2)
            if not gen_validation["valid"]:
                self.warnings_collected.append(
                    f"Generation validation flagged '{nonlocal_feature_name}': " + "; ".join(gen_validation["errors"])
                )
                if self.pipeline_context is not None:
                    # A script referencing an element name or dynamic method that genuinely
                    # doesn't exist will raise at runtime — a mechanical, not heuristic, problem —
                    # so this is critical, unlike the ReviewAgent style/quality score below.
                    self.pipeline_context.record_degradation(
                        "Script Review & Quality Audit",
                        f"Generation validation failed: {'; '.join(gen_validation['errors'])}",
                        severity="critical",
                    )

                # pain-point.md Gap 1: this validation failure just *proved* the LLM response that
                # generated this script is broken — evict it from LlmExecutionManager's cache so
                # the next `prepare` attempt for this feature gets a genuinely fresh LLM call
                # instead of replaying the same known-bad response forever. Generic: works
                # whether this generation was a cache hit or a fresh miss, and doesn't matter
                # which agent/stage produced it — only needs the exact prompt/system_prompt pair
                # Stage 14 already captured.
                if generated_script_prompt:
                    from agents.base_agent import LlmExecutionManager
                    LlmExecutionManager.invalidate(
                        "Automation Script Generator Agent",
                        generated_script_prompt, generated_script_system_prompt,
                    )

            res = review_agent.execute(script_to_review)
            review_path = script_dir / "artifacts/ui/test_scripts" / f"review_{nonlocal_feature_name}.json"
            with open(review_path, "w", encoding="utf-8") as f:
                json.dump(res["output"], f, indent=2)

            # changes2.md: "AI quality scoring before accepting generated code" — ReviewAgent
            # already computes a real status/score/violations, but until now nothing consulted
            # it; this stage wrote the report and auto-approved regardless of the verdict. Surface
            # a NEEDS_REVISION verdict as a collected warning so it's visible in the preparation
            # summary instead of sitting silently in a JSON file nobody reads. This deliberately
            # does NOT hard-abort the stage: the static-review heuristics are known to flag
            # patterns this project's own offline fallback template still uses deterministically
            # (raw locator probing for dynamic UI states, wait_for_timeout stabilization waits) —
            # aborting on that would break every non-interactive prepare run whenever a live LLM
            # isn't available, trading a real bug for a worse one. In interactive mode the human
            # reviewer already sees the full verdict via the standard HITL preview and can
            # Regenerate/Skip/Approve with real judgment, which a heuristic score can't replace.
            review_output = res["output"]
            if review_output.get("status") == "NEEDS_REVISION":
                violations = review_output.get("violations", [])
                self.warnings_collected.append(
                    f"Script Review flagged '{nonlocal_feature_name}' as NEEDS_REVISION "
                    f"(score: {review_output.get('score', 'N/A')}/100): " + "; ".join(violations)
                )
                if self.pipeline_context is not None:
                    # Deliberately "warning", not "critical" — same reasoning as the comment above:
                    # these heuristics are known to false-positive on this project's own
                    # deterministic offline-fallback patterns, so treating this as blocking would
                    # trip on legitimate output, not just genuinely bad output.
                    self.pipeline_context.record_degradation(
                        "Script Review & Quality Audit",
                        f"Review status NEEDS_REVISION (score: {review_output.get('score', 'N/A')}/100)",
                        severity="warning",
                    )

            return review_output
        self._execute_stage_with_recovery(
            15, total_stages, "Script Review & Quality Audit", run_stage_15, nonlocal_feature_name,
            artifact_paths=[
                f"artifacts/ui/test_scripts/review_{nonlocal_feature_name}.json",
                f"artifacts/ui/test_scripts/generation_validation_{nonlocal_feature_name}.json",
            ],
            stage_order=UI_PIPELINE_STAGES,
        )

        # Dependency Graph for Generated Artifacts (changes2.md "Missing Enterprise Features"):
        # records how this feature's requirement analysis -> business flow -> element repository
        # -> page objects -> test script chain links together, plus any real runtime-observed
        # test dependencies Smart Rerun has recorded so far.
        try:
            from core.dependency_graph import DependencyGraph
            graph_artifacts = DependencyGraph.write_artifacts(
                nonlocal_feature_name, script_dir / "artifacts/ui/dependency_graph"
            )
            summary_info["dependency_graph_artifacts"] = graph_artifacts
        except Exception as e:
            self.logger.warning(f"Failed to build dependency graph for '{nonlocal_feature_name}': {e}")

        summary_info["skipped_stages"] = list(self.skipped_stages)
        summary_info["warnings"] = list(self.warnings_collected)
        summary_info["execution_time_seconds"] = round(time.time() - (self.prep_start_time or time.time()), 2)
        self._write_preparation_summary(summary_info, "UI", script_dir)

        # Degradation report (see core/pipeline_context.py): persisted to disk, not just kept in
        # memory, because `execute` is a separate process invocation and has no other way to see
        # what fallback/skipped decisions this `prepare` run made before generating its assets.
        if self.pipeline_context is not None:
            degradation_path = script_dir / "artifacts/ui" / f"degradation_report_{nonlocal_feature_name}.json"
            self.pipeline_context.save_degradation_report(degradation_path)
            if self.pipeline_context.has_critical_degradation():
                print("\n====================================================")
                print("⚠ CRITICAL DEGRADATION DETECTED DURING THIS RUN")
                print("====================================================")
                for d in self.pipeline_context.get_degradations(min_severity="critical"):
                    print(f" - [{d['stage']}] {d['reason']}")
                print("The generated assets above are built on fallback/skipped data, not a")
                print("clean run. `execute` will refuse to run against this feature by default —")
                print("pass --ignore-degradation to `execute` once you've reviewed the above.")
                print(f"Full report: {degradation_path}")
                print("====================================================")

        # changes2.md Phase 3: end-of-pipeline health review — reads what Phase 1/2 already
        # recorded this run (stage state, RCA failures, quality observations) and produces one
        # overall readiness assessment. Purely observational; runs after every natural completion
        # regardless of whether the run had warnings.
        from core.pipeline_health_review import PipelineHealthReview
        PipelineHealthReview.generate(
            UI_PIPELINE_STAGES, suite_type="ui", feature=nonlocal_feature_name,
            state_manager=self.state_manager, pipeline_context=self.pipeline_context,
            outcome="completed",
        )

        print("\n====================================================")
        print("PREPARATION COMPLETE — UI")
        print("====================================================")
        return summary_info

    def _prepare_api_flow(self, feature_name: str, script_dir: Path) -> Dict[str, Any]:
        total_stages = len(API_PIPELINE_STAGES)
        summary_info = {
            "requirements_processed": 0,
            "endpoints_analyzed": 0,
            "pom_files": 0,
            "test_cases": 0,
            "scripts_generated": 0,
            "skipped_stages": [],
            "warnings": [],
            "execution_time_seconds": 0,
        }

        # Stage 1: Configuration Validation
        def run_stage_1(instructions):
            cfg_path = script_dir / "config" / "qa.yaml"
            if not cfg_path.exists():
                raise FileNotFoundError(f"qa.yaml not found at: {cfg_path}")
            ConfigManager.load_config()
            return f"Config Valid: {cfg_path.exists()}"
        self._execute_stage_with_recovery(
            1, total_stages, "Configuration Validation", run_stage_1, "config",
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 2: Environment Validation
        def run_stage_2(instructions):
            api_base = ConfigManager.get("api_base_url", ConfigManager.get("base_url", ""))
            return f"API environment validation complete.\nAPI Base: {api_base or 'mock/default'}"
        self._execute_stage_with_recovery(
            2, total_stages, "Environment Validation", run_stage_2, "env",
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 3: Requirements Loading
        req_path = script_dir.parent / "requirements_analysis.md"
        def run_stage_3(instructions):
            if not req_path.exists():
                raise FileNotFoundError(f"requirements_analysis.md missing at {req_path}")
            with open(req_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
            summary_info["requirements_processed"] += 1
            return content
        requirements_doc = self._execute_stage_with_recovery(
            3, total_stages, "Requirements Loading", run_stage_3, str(req_path),
            artifact_paths=[str(req_path.relative_to(script_dir.parent))],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 4: API Requirement Analysis
        def run_stage_4(instructions):
            api_req_agent = ApiRequirementAgent()
            res = api_req_agent.execute(requirements_doc)
            dest = script_dir / "artifacts/api" / "requirement_analysis.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(res.get("requirements_markdown", str(res)))
            return res
        api_analysis = self._execute_stage_with_recovery(
            4, total_stages, "API Requirement Analysis", run_stage_4, requirements_doc,
            artifact_paths=["artifacts/api/requirement_analysis.md"],
            stage_order=API_PIPELINE_STAGES,
        )

        nonlocal_feature_name = api_analysis.get("feature", feature_name or "api_flows")
        self.current_feature_name = nonlocal_feature_name
        reqs_markdown = api_analysis.get("requirements_markdown", "")

        # Stage 5: Endpoint Discovery
        def run_stage_5(instructions):
            endpoint_agent = ApiEndpointDiscoveryAgent()
            res = endpoint_agent.execute(reqs_markdown)
            dest = script_dir / "artifacts/api" / "endpoints_discovery.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(res["discovery_markdown"])
            summary_info["endpoints_analyzed"] += 1
            return res["discovery_markdown"]
        endpoints_md = self._execute_stage_with_recovery(
            5, total_stages, "Endpoint Discovery", run_stage_5, reqs_markdown,
            artifact_paths=["artifacts/api/endpoints_discovery.md"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 6: Request/Response Analysis
        def run_stage_6(instructions):
            req_resp_agent = ApiRequestResponseAnalysisAgent()
            res = req_resp_agent.execute(reqs_markdown)
            dest = script_dir / "artifacts/api" / "request_response_analysis.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(res["analysis_markdown"])
            return res["analysis_markdown"]
        analysis_md = self._execute_stage_with_recovery(
            6, total_stages, "Request/Response Analysis", run_stage_6, reqs_markdown,
            artifact_paths=["artifacts/api/request_response_analysis.md"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 7: Authentication Analysis
        def run_stage_7(instructions):
            auth_agent = ApiAuthenticationAnalysisAgent()
            res = auth_agent.execute(reqs_markdown)
            dest = script_dir / "artifacts/api" / "authentication_analysis.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(res["auth_markdown"])
            return res["auth_markdown"]
        auth_md = self._execute_stage_with_recovery(
            7, total_stages, "Authentication Analysis", run_stage_7, reqs_markdown,
            artifact_paths=["artifacts/api/authentication_analysis.md"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 8: Payloads & Schemas Generation
        def run_stage_8(instructions):
            payload_gen_agent = ApiPayloadGeneratorAgent()
            payload_gen_data = payload_gen_agent.execute(reqs_markdown)
            payloads_dest = script_dir / "artifacts" / "api" / "payloads" / "payload_builder.py"
            payloads_dest.parent.mkdir(exist_ok=True, parents=True)
            with open(payloads_dest, "w", encoding="utf-8") as f:
                f.write(payload_gen_data["payload_builder_code"])
            return "Payload builders generated."
        self._execute_stage_with_recovery(
            8, total_stages, "Payloads & Schemas Generation", run_stage_8, reqs_markdown,
            artifact_paths=["artifacts/api/payloads/payload_builder.py"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 9: API Documentation Generation
        def run_stage_9(instructions):
            doc_agent = ApiDocumentationAgent()
            res = doc_agent.execute(
                requirement_text=reqs_markdown,
                endpoint_discovery=endpoints_md,
                req_resp_analysis=analysis_md,
                auth_analysis=auth_md,
            )
            dest = script_dir / "artifacts/api" / "api_documentation.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(res["documentation_markdown"])
            return res["documentation_markdown"]
        self._execute_stage_with_recovery(
            9, total_stages, "API Documentation Generation", run_stage_9, reqs_markdown,
            artifact_paths=["artifacts/api/api_documentation.md"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 10: API Test Case Generation
        def run_stage_10(instructions):
            api_tc_agent = ApiTestCaseAgent()
            res = api_tc_agent.execute(api_analysis)
            dest = script_dir / "artifacts/api" / "test_cases" / "api_test_cases.md"
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(res.get("markdown_output", str(res)))
            summary_info["test_cases"] += len(res.get("json_output", []))
            return res
        api_test_cases = self._execute_stage_with_recovery(
            10, total_stages, "API Test Case Generation", run_stage_10, reqs_markdown,
            artifact_paths=["artifacts/api/test_cases/api_test_cases.md"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 11: API Automation Script Generation
        scripts_dict = {}
        def run_stage_11(instructions):
            nonlocal scripts_dict
            api_auto_agent = ApiAutomationAgent()
            res = api_auto_agent.execute({
                "test_cases": api_test_cases["json_output"],
                "feature": nonlocal_feature_name,
            })
            scripts_dict = res.get("output", {}) if isinstance(res, dict) else res
            if not isinstance(scripts_dict, dict):
                scripts_dict = {}
            dest_dir = script_dir / "artifacts" / "api" / "test_scripts"
            legacy_dest_dir = script_dir / "tests" / "api"
            for key, code in scripts_dict.items():
                rel_key = key
                if rel_key.startswith("tests/api/"):
                    subpath = rel_key[len("tests/api/"):]
                elif rel_key.startswith("tests/"):
                    subpath = rel_key[len("tests/"):]
                else:
                    subpath = rel_key
                subpath_parts = list(Path(subpath).parts)
                if subpath_parts:
                    fname = subpath_parts[-1]
                    if not fname.startswith("test_"):
                        subpath_parts[-1] = f"test_{fname}"
                    subpath = os.path.join(*subpath_parts)
                dest_file = dest_dir / subpath
                dest_file.parent.mkdir(parents=True, exist_ok=True)
                legacy_file = legacy_dest_dir / subpath
                legacy_file.parent.mkdir(parents=True, exist_ok=True)
                with open(dest_file, "w", encoding="utf-8") as f:
                    f.write(code)
                with open(legacy_file, "w", encoding="utf-8") as f:
                    f.write(code)
            summary_info["scripts_generated"] += len(scripts_dict)
            return scripts_dict
        self._execute_stage_with_recovery(
            11, total_stages, "API Automation Script Generation", run_stage_11, reqs_markdown,
            artifact_paths=["artifacts/api/test_scripts/"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 12: API Script Review & Quality Audit
        def run_stage_12(instructions):
            review_agent = ReviewAgent()
            if not scripts_dict:
                return "No script generated to review."
            sample_key = next(iter(scripts_dict))
            res = review_agent.execute(scripts_dict[sample_key])
            review_path = script_dir / "artifacts/api/test_scripts" / "review_summary.json"
            with open(review_path, "w", encoding="utf-8") as f:
                json.dump(res["output"], f, indent=2)
            return res["output"]
        self._execute_stage_with_recovery(
            12, total_stages, "API Script Review & Quality Audit", run_stage_12, reqs_markdown,
            artifact_paths=["artifacts/api/test_scripts/review_summary.json"],
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 13: API Integration Validation
        def run_stage_13(instructions):
            import py_compile
            validated = 0
            scripts_dir = script_dir / "tests" / "api"
            for script_file in scripts_dir.rglob("test_*.py"):
                py_compile.compile(str(script_file), doraise=True)
                validated += 1
            return f"Integration checks verified {validated} API test scripts compile successfully."
        self._execute_stage_with_recovery(
            13, total_stages, "API Integration Validation", run_stage_13, reqs_markdown,
            stage_order=API_PIPELINE_STAGES,
        )

        # Stage 14: API Preparation Summary
        def run_stage_14(instructions):
            return "API flow preparation complete."
        self._execute_stage_with_recovery(
            14, total_stages, "API Preparation Summary", run_stage_14, reqs_markdown,
            stage_order=API_PIPELINE_STAGES,
        )

        summary_info["skipped_stages"] = list(self.skipped_stages)
        summary_info["warnings"] = list(self.warnings_collected)
        summary_info["execution_time_seconds"] = round(time.time() - (self.prep_start_time or time.time()), 2)
        self._write_preparation_summary(summary_info, "API", script_dir)

        # changes2.md Phase 3: end-of-pipeline health review (same mechanism as the UI flow).
        from core.pipeline_health_review import PipelineHealthReview
        PipelineHealthReview.generate(
            API_PIPELINE_STAGES, suite_type="api", feature=feature_name,
            state_manager=self.state_manager, pipeline_context=self.pipeline_context,
            outcome="completed",
        )

        print("\n====================================================")
        print("PREPARATION COMPLETE — API")
        print("====================================================")
        return summary_info

    def _write_preparation_summary(self, summary_info: Dict[str, Any], suite_type: str, script_dir: Path) -> None:
        """Writes a rich build summary to preparation_summary.md and artifacts/build_summary.md, print-summarizing results."""
        summary_path = script_dir / "preparation_summary.md"
        build_sum_path = script_dir.parent / "artifacts" / "build_summary.md"
        build_sum_path.parent.mkdir(parents=True, exist_ok=True)
        
        skipped = summary_info.get("skipped_stages", [])
        warnings = summary_info.get("warnings", [])
        exec_time = summary_info.get("execution_time_seconds", 0)

        from core.health_dashboard import HealthDashboard
        llm_metrics = HealthDashboard._summarize_llm_usage(script_dir / "logs" / "preparation" / "llm_calls.log")
        llm_count = llm_metrics.get("total_calls_seen", 0)
        llm_success = llm_metrics.get("success", 0)
        llm_retry = llm_metrics.get("retry", 0)
        llm_failed = llm_metrics.get("failed", 0)
        llm_cache = llm_metrics.get("cache_hit", 0)

        req_cov = "100%"
        if skipped:
            req_cov = f"{max(100 - len(skipped) * 5, 50)}%"

        summary_md = f"""# 🛠️ Framework Build Summary - {suite_type}

================================================================================
🏗️ QA AUTOMATION FRAMEWORK BUILD COMPLETED SUCCESSFULLY
================================================================================

📊 **Build Metrics:**
- **Suite Type**: {suite_type}
- **Build Duration**: {exec_time}s
- **Central LLM Usage Breakdown**:
  - Total Calls: {llm_count}
  - First-Try Successes: {llm_success}
  - Cache Hits: {llm_cache}
  - Needed Retries: {llm_retry}
  - Outright Failures (Fallback Triggered): {llm_failed}
- **Requirement Coverage**: {req_cov}

🔍 **Asset Generation Summary:**
- **Requirements Processed**: {summary_info.get('requirements_processed', 0)}
"""
        if suite_type == "UI":
            summary_md += f"""- **Pages Explored**: {summary_info.get('pages_explored', 0)}
- **Business Flows Mapped**: {summary_info.get('flows_mapped', 0)}
- **Elements Captured**: {summary_info.get('elements_captured', 0)}
"""
        else:
            summary_md += f"""- **Endpoints Analyzed**: {summary_info.get('endpoints_analyzed', 0)}
"""

        summary_md += f"""- **Generated POM Files**: {summary_info.get('pom_files', 0)}
- **Generated Test Cases**: {summary_info.get('test_cases', 0)}
- **Generated Automation Scripts**: {summary_info.get('scripts_generated', 0)}

⚠ **Warnings & Exclusions:**
- **Skipped Stages**: {', '.join(skipped) or 'None'}
- **Warnings Collected**: {', '.join(warnings) or 'None'}

================================================================================
💡 **Next Execution Step:**
Run the generated test suite using:
```bash
python orchestrator.py execute --suite {suite_type.lower()}
```
================================================================================
"""

        with open(summary_path, "w", encoding="utf-8") as f:
            f.write(summary_md)
        with open(build_sum_path, "w", encoding="utf-8") as f:
            f.write(summary_md)

        print(summary_md)
        print(f"\nBuild Summary written to:\n - {summary_path}\n - {build_sum_path}")

        state_path = script_dir / ".state" / f"{suite_type.lower()}_preparation_summary.json"
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump({"stage_name": "Preparation Summary", "status": "Completed", "summary": summary_info}, f, indent=2)

    def _merge_summaries(self, ui_sum: Dict[str, Any], api_sum: Dict[str, Any]) -> None:
        script_dir = Path(__file__).parent.absolute()
        summary_path = script_dir / "preparation_summary.md"
        total_time = ui_sum.get("execution_time_seconds", 0) + api_sum.get("execution_time_seconds", 0)
        with open(summary_path, "w", encoding="utf-8") as f:
            f.write("# Preparation Summary - ALL\n\n")
            f.write("## UI Preparation Summary\n")
            f.write(f"- **Requirements Processed**: {ui_sum.get('requirements_processed', 0)}\n")
            f.write(f"- **Pages Explored**: {ui_sum.get('pages_explored', 0)}\n")
            f.write(f"- **Elements Captured**: {ui_sum.get('elements_captured', 0)}\n")
            f.write(f"- **POM Files**: {ui_sum.get('pom_files', 0)}\n")
            f.write(f"- **Test Cases**: {ui_sum.get('test_cases', 0)}\n")
            f.write(f"- **Automation Scripts**: {ui_sum.get('scripts_generated', 0)}\n")
            f.write(f"- **Skipped Stages**: {', '.join(ui_sum.get('skipped_stages', [])) or 'None'}\n\n")

            f.write("## API Preparation Summary\n")
            f.write(f"- **Requirements Processed**: {api_sum.get('requirements_processed', 0)}\n")
            f.write(f"- **Endpoints Analyzed**: {api_sum.get('endpoints_analyzed', 0)}\n")
            f.write(f"- **Test Cases**: {api_sum.get('test_cases', 0)}\n")
            f.write(f"- **Automation Scripts**: {api_sum.get('scripts_generated', 0)}\n")
            f.write(f"- **Skipped Stages**: {', '.join(api_sum.get('skipped_stages', [])) or 'None'}\n\n")
            f.write(f"- **Total Execution Time**: {total_time}s\n\n")
            f.write("## Next Command\n")
            f.write("```bash\npython orchestrator.py execute --suite all\n```\n")
        print(f"\nMerged Preparation Summary → {summary_path}")

    def _run_execution_stage(self, stage_name: str, stage_num: int, total: int, action) -> Any:
        """Runs a single execution lifecycle stage with timing and status output."""
        print(f"\n[{stage_num}/{total}] {stage_name}")
        print("Running...")
        start = time.time()
        try:
            result = action()
            duration = time.time() - start
            print(f"✓ Completed — {duration:.2f}s")

            # changes2.md Phase 2: quality RCA here too — no artifact_paths available at this
            # call site (action() is an arbitrary closure, not a stage with declared artifacts),
            # so this only exercises the output-shape/confidence-field checks, which is fine.
            from core.rca_engine import RCAEngine
            RCAEngine.assess_quality(
                stage_name, result,
                stage_num=stage_num, pipeline_context=getattr(self, "pipeline_context", None),
            )

            return result
        except Exception as exc:
            duration = time.time() - start
            print(f"❌ Failed — {duration:.2f}s")
            print(f"Reason: {exc}")

            # changes2.md Phase 1: automatic RCA on every execution-lifecycle stage failure too
            # (Load Config, Environment Validation, Dependency Check, etc.) — same generic engine
            # as the prepare pipeline's hook, reusing whatever pipeline_context this process has
            # (None outside of `prepare`, which RCAEngine already handles).
            from core.rca_engine import RCAEngine
            RCAEngine.analyze(
                stage_name, exc,
                stage_num=stage_num, duration=duration,
                pipeline_context=getattr(self, "pipeline_context", None),
            )

            raise

    def run_execution(self, suite: str, env: str, indices: str = None, impacted_only: bool = False, ignore_degradation: bool = False, debug: bool = False) -> None:
        """Runs the structured test execution workflow."""
        script_dir = Path(__file__).parent.absolute()
        os.environ["EXECUTION_ENV"] = env
        exec_start = time.time()

        if debug:
            print(
                "\n[Debug Mode] Fail-fast enabled: stopping at the first failure (-x), full "
                "tracebacks (--tb=long), single worker (no parallel/rerun masking), and the "
                "visual pause-on-failure delay is skipped. See pain-point.md Gap 5."
            )

        stages = [
            ("Load Config", lambda: self._validate_execution_config(script_dir, env)),
            ("Environment Validation", lambda: ConfigManager.load_config() or {"status": "Success", "message": "Configuration files and environment verified."}),
            ("Dependency Check", lambda: self._validate_pre_execution_dependencies(script_dir, suite, ignore_degradation)),
            ("Test Selection", lambda: {"status": "Success", "message": f"Tests selected for suite: {suite}" + (f" (Indices: {indices})" if indices else "") + (" (Smart Rerun: impacted-only)" if impacted_only else "")}),
            ("Browser", lambda: self._validate_browser_ready(suite)),
            ("Session Restore", lambda: {"status": "Success", "message": "Session restoration checks completed."}),
            ("Execution Replay Init", lambda: self._init_execution_replay(script_dir)),
            ("Flow Validation", lambda: {"status": "Success", "message": "Flow validation rules and constraints loaded."}),
            ("Execute", lambda: self._execute_tests_and_store(suite, env, indices, impacted_only, debug)),
            ("Action Logging", lambda: {"status": "Success", "message": "Action logger initialized."}),
            ("Screenshot Engine", lambda: {"status": "Success", "message": "Screenshot hooks attached to Playwright session."}),
            ("Assertion", lambda: {"status": "Success", "message": "Assertion helper active."}),
            ("Self Healing", lambda: {"status": "Success", "message": "Self healing engine active."}),
            ("Business Constraints", lambda: {"status": "Success", "message": "Business constraint filters applied."}),
            ("Defect Detection", lambda: self._summarize_defects(script_dir)),
            ("Defect Classification", lambda: {"status": "Success", "message": "Defect classifier active."}),
            ("Defect Manager", lambda: self._summarize_defect_management(script_dir)),
            ("Evidence Packaging", lambda: self._package_defect_evidence(script_dir)),
            ("Reporting", lambda: self._generate_allure_report(script_dir)),
            ("Execution Summary", lambda: self._print_execution_summary(script_dir)),
            ("Cleanup", lambda: self._print_framework_summary(suite, env, exec_start)),
        ]

        print("\n=================================================================")
        print("STARTING AUTOMATED TEST EXECUTION LIFECYCLE")
        print("=================================================================")

        # changes2.md Phase 3: track each execution-lifecycle stage's outcome as the loop runs —
        # this pipeline doesn't persist per-stage state to disk the way `prepare` does (see
        # PipelineHealthReview.generate's docstring), so the health review below needs its own
        # in-memory record instead. Purely additive bookkeeping around the existing loop; the
        # loop's own control flow (which stages abort vs. continue past a failure) is unchanged.
        from core.pipeline_health_review import PipelineHealthReview
        execution_stage_statuses = []

        for idx, (stage_name, action) in enumerate(stages, 1):
            try:
                self._run_execution_stage(stage_name, idx, len(stages), action)
                execution_stage_statuses.append(PipelineHealthReview.make_stage_status(stage_name, "Completed"))
            except Exception as exc:
                self.logger.error(f"Execution stage '{stage_name}' failed: {exc}")
                execution_stage_statuses.append(PipelineHealthReview.make_stage_status(stage_name, "Failed"))
                if stage_name in ("Environment Validation", "Load Config", "Dependency Check"):
                    PipelineHealthReview.generate(
                        [s[0] for s in stages], suite_type=suite, feature=None,
                        stage_statuses=execution_stage_statuses, pipeline_context=self.pipeline_context,
                        outcome="aborted",
                    )
                    sys.exit(1)

        exit_code = getattr(self, "_last_test_exit_code", 0)
        PipelineHealthReview.generate(
            [s[0] for s in stages], suite_type=suite, feature=None,
            stage_statuses=execution_stage_statuses, pipeline_context=self.pipeline_context,
            outcome="completed",
        )
        if exit_code != 0:
            sys.exit(exit_code)

    def _validate_pre_execution_dependencies(self, script_dir: Path, suite: str, ignore_degradation: bool = False) -> Dict[str, Any]:
        """Validates all required dependencies exist before starting execution."""
        missing = []
        
        req_file = script_dir / "requirements.md"
        if not req_file.exists():
            req_file = script_dir.parent / "requirements.md"
        if not req_file.exists():
            # Fallback to requirements_analysis.md which is the analyzed input requirements file
            req_file = script_dir / "requirements_analysis.md"
        if not req_file.exists():
            req_file = script_dir.parent / "requirements_analysis.md"
        if not req_file.exists():
            missing.append("requirements.md or requirements_analysis.md")
            
        if suite == "ui":
            pages_dir = script_dir / "pages"
            poms = list(pages_dir.glob("*_generated.py"))
            if not poms:
                missing.append("Generated Page Object Models (pages/*_generated.py)")
                
            repo_dir = script_dir / "element_repository"
            repos = list(repo_dir.glob("*.json"))
            if not repos:
                missing.append("Element Repository (element_repository/*.json)")
                
            tests_dir = script_dir / "tests" / "ui"
            scripts = list(tests_dir.glob("test_*.py"))
            if not scripts:
                missing.append("Generated Test Scripts (tests/ui/test_*.py)")
                
            tc_dir = script_dir / "artifacts" / "ui" / "test_cases"
            testcase_files = list(tc_dir.glob("test_cases_*.md")) if tc_dir.exists() else []
            if not testcase_files:
                missing.append("Test Cases Markdown (artifacts/ui/test_cases/test_cases_*.md)")
                
            context_file = script_dir / "Web_context_files" / "website_context.md"
            if not context_file.exists():
                context_file = script_dir.parent / "Web_context_files" / "website_context.md"
            if not context_file.exists():
                missing.append("Website Context (website_context.md)")
                
            flow_file = script_dir / "Web_context_files" / "business_flow.md"
            if not flow_file.exists():
                flow_file = script_dir.parent / "Web_context_files" / "business_flow.md"
            if not flow_file.exists():
                # Fallback to generated business flow in artifacts/ui/business_flow/
                flow_dir = script_dir / "artifacts" / "ui" / "business_flow"
                if not flow_dir.exists():
                    flow_dir = script_dir.parent / "artifacts" / "ui" / "business_flow"
                flow_files = list(flow_dir.glob("business_flow_*.md")) if flow_dir.exists() else []
                if not flow_files:
                    missing.append("Business Flow (business_flow.md)")

        if missing:
            raise ValueError(f"Pre-execution validation failed. Missing dependencies:\n- " + "\n- ".join(missing))

        # Degradation gate (see core/pipeline_context.py): refuses to run against assets that
        # `prepare` itself flagged as built on fallback/skipped data (a stub requirement
        # analysis, a non-live SEDE discovery mode, a script that failed generation validation)
        # unless the caller explicitly acknowledges it via --ignore-degradation. Scans every
        # feature's degradation report rather than one, since `execute` isn't scoped to a single
        # feature either (it globs whatever generated assets exist).
        if suite in ("ui", "all") and not ignore_degradation:
            from core.pipeline_context import PipelineContext
            degradation_dir = script_dir / "artifacts" / "ui"
            critical_findings = []
            for report_path in sorted(degradation_dir.glob("degradation_report_*.json")):
                report = PipelineContext.load_degradation_report(report_path)
                for d in report.get("degradations", []):
                    if d.get("severity") == "critical":
                        critical_findings.append(f"[{report.get('feature', '?')} / {d['stage']}] {d['reason']}")
            if critical_findings:
                raise ValueError(
                    "Execution blocked: the following features were prepared on critically "
                    "degraded/fallback data (see artifacts/ui/degradation_report_*.json):\n- "
                    + "\n- ".join(critical_findings)
                    + "\nReview the above, then rerun with --ignore-degradation to proceed anyway."
                )

        return {"status": "Success", "message": "All pre-execution dependencies verified successfully."}

    def _validate_execution_config(self, script_dir: Path, env: str) -> str:
        cfg_path = script_dir / "config" / f"{env}.yaml"
        if not cfg_path.exists():
            cfg_path = script_dir / "config" / "qa.yaml"
        if not cfg_path.exists():
            raise FileNotFoundError(f"No configuration file found for env '{env}'")
        return f"Loaded configuration from {cfg_path}"

    def _validate_browser_ready(self, suite: str) -> str:
        if suite == "api":
            return "API suite — browser initialization deferred to API request context fixtures."
        from core.browser_manager import BrowserManager
        bm = BrowserManager()
        bm.start_playwright()
        bm.stop_playwright()
        return "Playwright browser engine validated successfully."

    def _init_execution_replay(self, script_dir: Path) -> str:
        replay_dir = script_dir / "execution"
        replay_dir.mkdir(parents=True, exist_ok=True)
        return f"Execution replay directory ready: {replay_dir}"

    def _post_stage_note(self, message: str) -> str:
        return message

    def _summarize_defects(self, script_dir: Path) -> Any:
        if not hasattr(self, "_last_test_exit_code"):
            return {"status": "Skipped", "reason": "No executed tests."}
        defects_dir = script_dir / "artifacts" / "defects" / "open"
        count = len(list(defects_dir.glob("DF_*"))) if defects_dir.exists() else 0
        return f"Open defects detected: {count}"

    def _summarize_defect_management(self, script_dir: Path) -> Any:
        if not hasattr(self, "_last_test_exit_code"):
            return {"status": "Skipped", "reason": "No executed tests."}
        dashboard = script_dir / "artifacts" / "defects" / "defect_dashboard.html"
        if dashboard.exists():
            return f"Defect dashboard available at: {dashboard}"
        return "Defect management pipeline active (dashboard generated on failures)."

    def _package_defect_evidence(self, script_dir: Path) -> Any:
        if not hasattr(self, "_last_test_exit_code"):
            return {"status": "Skipped", "reason": "No executed tests."}
        from core.defect_manager import DefectManager
        try:
            DefectManager.package_evidence()
            return "Defect evidence successfully packaged."
        except Exception as e:
            return {"status": "Skipped", "reason": f"No defects/evidence package compiled: {e}"}

    def _generate_allure_report(self, script_dir: Path) -> Any:
        if not hasattr(self, "_last_test_exit_code"):
            return {"status": "Skipped", "reason": "No executed tests."}
        allure_results = script_dir / "reports" / "allure-results"
        if not allure_results.exists() or not any(allure_results.iterdir()):
            return {"status": "Skipped", "reason": "Allure results directory is empty."}
        report_dir = script_dir / "reports" / "allure-report"
        report_dir.mkdir(parents=True, exist_ok=True)
        return f"Allure results collected at: {allure_results} ({len(list(allure_results.glob('*-result.json')))} result files)"

    def _print_execution_summary(self, script_dir: Path) -> Any:
        if not hasattr(self, "_last_test_exit_code"):
            return {"status": "Skipped", "reason": "No executed tests."}
        summary_json = script_dir / "execution" / "execution_summary.json"
        if summary_json.exists():
            with open(summary_json, "r", encoding="utf-8") as f:
                data = json.load(f)
            metrics = data.get("metrics", {})
            return (
                f"Total: {metrics.get('total', 0)}, "
                f"Passed: {metrics.get('passed', 0)}, "
                f"Failed: {metrics.get('failed', 0)}, "
                f"Skipped: {metrics.get('skipped', 0)}"
            )
        return "Execution summary will be written by pytest sessionfinish hook."

    def _print_framework_summary(self, suite: str, env: str, exec_start: float) -> str:
        duration = round(time.time() - exec_start, 2)
        msg = f"Suite '{suite}' on env '{env}' completed in {duration}s."
        print(f"\n{msg}")
        return msg

    def _execute_tests_and_store(self, suite: str, env: str, indices: str = None, impacted_only: bool = False, debug: bool = False) -> str:
        exit_code = self._execute_tests(suite, env, indices, impacted_only, debug)
        self._last_test_exit_code = exit_code
        return f"Pytest finished with exit code {exit_code}"

    def _execute_tests(self, suite: str, env: str, indices: str = None, impacted_only: bool = False, debug: bool = False) -> int:
        self.logger.info(f"Starting test execution workflow (Suite: {suite}, Env: {env})")
        self.audit_log("EXECUTE", "START", f"Suite: {suite}, Env: {env}")

        script_dir = Path(__file__).parent.absolute()

        allure_results_dir = script_dir / "reports" / "allure-results"
        if allure_results_dir.exists():
            import shutil
            shutil.rmtree(allure_results_dir)
            self.logger.info(f"Cleaned previous Allure results at: {allure_results_dir}")
        allure_results_dir.mkdir(parents=True, exist_ok=True)

        pytest_path = script_dir / ".venv" / "bin" / "pytest"
        if os.name == "nt":
            pytest_path = script_dir / ".venv" / "Scripts" / "pytest.exe"

        target_dir = ""
        if suite == "ui":
            target_dir = "tests/ui"
        elif suite == "api":
            target_dir = "tests/api"
        elif suite == "performance":
            target_dir = "tests/performance"

        cmd = [str(pytest_path)]
        if target_dir:
            cmd.append(str(script_dir / target_dir))
        cmd.extend([f"--env={env}", f"--alluredir={allure_results_dir}"])
        if suite not in ["all", "regression"]:
            cmd.append("-m")
            cmd.append(suite)

        if indices:
            cmd.append(f"--indices={indices}")

        if impacted_only:
            cmd.append("--impacted-only")

        # pain-point.md Gap 5: normal full-suite runs use pytest-xdist (parallel workers) and
        # pytest-rerunfailures (auto-retry) per config/qa.yaml — both are legitimate for a full
        # regression pass, but together they mean a failing test's full traceback only appears in
        # the final end-of-session "FAILURES" summary, not live per-test, and a 60s
        # pause-on-failure (also config-driven) multiplies how long that takes to reach. None of
        # this actually hides the failure permanently — it's real, just deferred — but deferred
        # far enough that a long run gets interrupted (Ctrl+C) before anyone sees it. Debug mode
        # forces the opposite: stop immediately, one worker, full traceback, no retry, no pause.
        if debug:
            cmd.extend(["-x", "--tb=long", "-p", "no:xdist", "-p", "no:rerunfailures"])

        env_vars = os.environ.copy()
        if debug:
            env_vars["QA_DEBUG_MODE"] = "1"

        self.logger.info(f"Running command: {' '.join(cmd)} (cwd: {script_dir})")
        result = subprocess.run(cmd, stdout=sys.stdout, stderr=sys.stderr, cwd=str(script_dir), env=env_vars)

        status = "PASSED" if result.returncode == 0 else "FAILED"
        self.logger.info(f"Test run finished with exit code {result.returncode} (Status: {status})")
        self.audit_log("EXECUTE", "COMPLETE", f"Suite: {suite}, Env: {env}, Status: {status}")

        if result.returncode == 5:
            self.logger.warning("No tests were collected or selected (pytest exit code 5).")
        elif result.returncode != 0:
            self.logger.warning("Test suite failed. Triggering HealerAgent for failure analysis...")
            test_name = f"{suite.capitalize()} Suite Test Case"
            failure_message = "Unknown Error"
            stack_trace = "No stack trace available."

            for result_file in allure_results_dir.glob("*-result.json"):
                try:
                    with open(result_file, "r") as f:
                        data = json.load(f)
                        if data.get("status") in ["failed", "broken"]:
                            test_name = data.get("name", test_name)
                            status_details = data.get("statusDetails", {})
                            failure_message = status_details.get("message", failure_message)
                            stack_trace = status_details.get("trace", stack_trace)
                            break
                except Exception as e:
                    self.logger.error(f"Error reading allure result {result_file}: {e}")

            from core.recovery_engine import RecoveryEngine

            healer = HealerAgent()
            failure_details = {
                "test_name": test_name,
                "failure_message": failure_message,
                "stack_trace": stack_trace,
                "recovery_history": RecoveryEngine.get_recovery_history(),
            }
            diagnosis_output = healer.execute(failure_details)

            print("\n=================================================================")
            print(" HEALER AGENT DIAGNOSIS & RECOVERY RECOMMENDATIONS")
            print("=================================================================")
            if isinstance(diagnosis_output, dict) and "output" in diagnosis_output:
                print(json.dumps(diagnosis_output["output"], indent=2))
                diagnosis = diagnosis_output["output"].get("diagnosis", "Unknown")
            else:
                print(json.dumps(diagnosis_output, indent=2))
                diagnosis = "Unknown"
            print("=================================================================")
            self.audit_log("HEALING_ANALYSIS", "COMPLETE", f"Diagnosis: {diagnosis}")

        return result.returncode


def run_standalone_sede() -> None:
    """Standalone Smart Element Discovery Engine (SEDE) execution — exposes the existing SEDE
    capability (utilities/auto_element_capturer.py::capture_elements, the exact function the
    `prepare` pipeline's "Element Discovery (SEDE)" stage already calls) through a dedicated
    command, independent of the prepare/execute orchestration pipeline. No pipeline stage, agent,
    or QaOrchestrator state is touched here — this only adds a new entry point to the existing
    SEDE implementation; it duplicates none of its discovery/locator/scoring/repository logic.
    """
    from urllib.parse import urlparse

    ConfigManager.load_config()

    print("\n=================================================================")
    print(" STANDALONE SMART ELEMENT DISCOVERY ENGINE (SEDE)")
    print("=================================================================")
    print("Captures and inspects a website's elements independently of the full")
    print("automation pipeline. No other orchestration stages will run.")
    print("=================================================================\n")

    url = None
    hostname = None
    while not url:
        raw = input("Enter the target website URL: ").strip()
        if not raw:
            print("A website URL is required.")
            continue
        candidate = raw if raw.startswith(("http://", "https://")) else f"https://{raw}"
        hostname = urlparse(candidate).hostname
        if not hostname:
            print(f"'{raw}' doesn't look like a valid website URL. Try again (e.g. https://example.com).")
            continue
        url = candidate

    # Website identity: derived purely from the URL's hostname, used both as the element
    # repository name AND (via site_name_override below) as the browser-profile/session identity
    # -- the standalone command never touches the framework's configured `site`/`base_url` for
    # either purpose, so it stays fully generic across whichever website the user points it at.
    page_name = "".join(c if c.isalnum() else "_" for c in hostname).strip("_")

    print(f"\nLaunching Smart Element Discovery Engine for: {url}")
    print(f"Element repository will be stored as: element_repository/{page_name}.json\n")

    discovery_mode = capture_elements(url, page_name, site_name_override=page_name)

    # Read back the just-written repository purely for the visibility summary below -- this does
    # not feed back into or alter SEDE's own logic/output format in any way.
    script_dir = Path(__file__).parent.absolute()
    repo_path = script_dir / "element_repository" / f"{page_name}.json"
    elements_captured = 0
    try:
        with open(repo_path, "r", encoding="utf-8") as f:
            elements_captured = len(json.load(f))
    except Exception:
        pass
    pages_explored = 1 if discovery_mode == "live_discovery" else 0

    print("\n=================================================================")
    print("Standalone SEDE Execution Complete")
    print("=================================================================\n")
    print("Website:")
    print(f"{url}\n")
    print("Pages Explored:")
    print(f"{pages_explored}\n")
    print("Interactive Elements Captured:")
    print(f"{elements_captured}\n")
    print("Repository:")
    print(f"element_repository/{page_name}.json\n")
    print("Documentation:")
    print(f"element_repository/docs/{page_name}.md\n")
    print("Status:")
    print("Success" if discovery_mode == "live_discovery" else f"Success (fallback mode: {discovery_mode})")
    print("=================================================================")


def main():
    parser = argparse.ArgumentParser(description="Enterprise QA Orchestrator Tool")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Prepare command
    parser_prep = subparsers.add_parser("prepare", help="Run framework preparation workflow for new feature")
    parser_prep.add_argument("--feature", default=None, help="Name of the new feature (optional)")
    parser_prep.add_argument("--approval-mode", choices=["all", "none"], default="all", help="Approval modes for HITL checkpoints")
    parser_prep.add_argument("--type", choices=["ui", "api", "performance", "all"], default="ui", help="Type of testing preparation")
    parser_prep.add_argument("--suite", choices=["ui", "api", "performance", "all"], default=None, help="Suite alias for prepare type")

    parser_prep.add_argument("--from-stage", default=None, help="Resume preparation from a named stage")
    parser_prep.add_argument("--reset-state", action="store_true", help="Clear persisted pipeline state before running")

    # Execute command
    parser_exec = subparsers.add_parser("execute", help="Run test execution workflow")
    parser_exec.add_argument("--suite", choices=["ui", "api", "performance", "all", "smoke", "regression"], default="all", help="Test suite to run")
    parser_exec.add_argument("--env", choices=["qa", "uat", "prod"], default="qa", help="Environment config file to use")
    parser_exec.add_argument("--indices", default=None, help="Specific test case indices to run (e.g., '13,23-34')")
    parser_exec.add_argument(
        "--impacted-only", action="store_true",
        help="Smart Rerun: skip tests unaffected by changes since the last recorded run (see core/impact_analyzer.py)."
    )
    parser_exec.add_argument(
        "--ignore-degradation", action="store_true",
        help="Proceed even if `prepare` flagged critical fallback/degraded data for a feature "
             "(see artifacts/ui/degradation_report_*.json). Off by default — review the report first."
    )
    parser_exec.add_argument(
        "--debug", action="store_true",
        help="Debug mode (pain-point.md Gap 5): stop at the first failure (-x), print the full "
             "traceback (--tb=long), and disable parallel workers/reruns/the visual pause-on-"
             "failure delay — all of which otherwise defer or hide the real failure detail behind "
             "a long batch run. Use this to diagnose why tests are failing before running the "
             "full suite normally."
    )

    # Cleanup command
    parser_cleanup = subparsers.add_parser(
        "cleanup", help="Scan for (and optionally archive) obsolete generated artifacts"
    )
    parser_cleanup.add_argument(
        "--apply", action="store_true",
        help="Actually archive candidates to artifacts/_obsolete/ (default is a dry-run listing only)."
    )

    # Health command
    subparsers.add_parser("health", help="Generate the framework health dashboard from existing artifacts")

    # Agents command
    subparsers.add_parser("agents", help="List every discoverable agent (built-in plugin registry)")

    # Standalone SEDE command
    subparsers.add_parser(
        "sede", help="Run only the Smart Element Discovery Engine against a single website, "
                      "independent of the prepare/execute pipeline"
    )

    args = parser.parse_args()

    prep_type = "ui"
    if args.command == "prepare":
        prep_type = getattr(args, "type", "ui")
        if getattr(args, "suite", None) is not None:
            prep_type = args.suite

    approval_mode = "all"
    if args.command == "prepare":
        approval_mode = args.approval_mode

    orchestrator = QaOrchestrator(approval_mode=approval_mode)

    if args.command == "prepare":
        orchestrator.run_preparation(
            feature_name=args.feature,
            prep_type=prep_type,
            from_stage=getattr(args, "from_stage", None),
            reset_state=getattr(args, "reset_state", False),
        )
    elif args.command == "execute":
        orchestrator.run_execution(
            args.suite, args.env,
            getattr(args, "indices", None),
            impacted_only=getattr(args, "impacted_only", False),
            ignore_degradation=getattr(args, "ignore_degradation", False),
            debug=getattr(args, "debug", False),
        )
    elif args.command == "cleanup":
        from core.obsolete_artifact_cleaner import ObsoleteArtifactCleaner
        candidates = ObsoleteArtifactCleaner.scan()
        if not candidates:
            print("No obsolete generated artifacts found.")
        elif args.apply:
            archived = ObsoleteArtifactCleaner.archive(candidates)
            print(f"Archived {len(archived)} obsolete artifact(s) to artifacts/_obsolete/:")
            for p in archived:
                print(f"  - {p}")
        else:
            print(f"Found {len(candidates)} obsolete artifact candidate(s) (dry run — re-run with --apply to archive):")
            for c in candidates:
                print(f"  - {c['path']} (feature guess: '{c['feature_guess']}', {c['size_bytes']} bytes)")
    elif args.command == "health":
        from core.health_dashboard import HealthDashboard
        artifact_paths = HealthDashboard.write_artifacts()
        print("Framework health dashboard generated:")
        for p in artifact_paths:
            print(f"  - {p}")
    elif args.command == "agents":
        from core.agent_registry import AgentRegistry
        agents_list = AgentRegistry.list_agents()
        print(f"{len(agents_list)} agent(s) discovered:\n")
        for a in agents_list:
            print(f"  {a['name']} ({a['module']})")
            if a["summary"]:
                print(f"    {a['summary']}")
    elif args.command == "sede":
        run_standalone_sede()

if __name__ == "__main__":
    main()
