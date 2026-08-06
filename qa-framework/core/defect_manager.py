import os
import json
import time
import re
import shutil
import platform
import urllib.request
import threading
from pathlib import Path
from typing import Dict, Any, List, Tuple
import sys

from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from agents.base_agent import BaseAgent

logger = LoggerManager.get_logger("defect_manager")

class DefectAgent(BaseAgent):
    """Subclass of BaseAgent to reuse call_gemini via LlmExecutionManager."""
    def __init__(self):
        super().__init__("Defect Analyzer Agent", constitutions=[])

class FailureDetectionEngine:
    @staticmethod
    def detect(item, call, rep) -> Dict[str, Any]:
        """Extracts failure metadata from pytest run execution report."""
        exc_type = "UnknownError"
        exc_msg = "No error message captured."
        stack_trace = ""
        
        if call.excinfo:
            exc_type = call.excinfo.type.__name__
            exc_msg = str(call.excinfo.value)
            # Format stack trace nicely
            import traceback
            stack_trace = "".join(traceback.format_tb(call.excinfo.tb))
            
        test_name = item.name
        file_path = str(item.fspath)
        
        # Determine module/feature
        module = "General"
        feature = "Unknown"
        
        parts = Path(file_path).parts
        if "api" in parts:
            module = "API"
            # Deduce API feature from path structure
            idx = parts.index("api")
            if len(parts) > idx + 1:
                feature = parts[idx + 1].capitalize()
        elif "ui" in parts:
            module = "UI"
            idx = parts.index("ui")
            if len(parts) > idx + 1:
                feature = parts[idx + 1].capitalize()
                
        # Parse parameterized values if any
        params = {}
        if hasattr(item, "callspec") and item.callspec:
            params = item.callspec.params
            
        return {
            "test_name": test_name,
            "file_path": file_path,
            "module": module,
            "feature": feature,
            "exception_type": exc_type,
            "exception_message": exc_msg,
            "stack_trace": stack_trace,
            "parameters": params,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }

class EvidenceCollectionEngine:
    @staticmethod
    def collect(item, call, rep, defect_dir: Path) -> Dict[str, Any]:
        """Collects files/data representing failure environment context."""
        evidence = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "os": platform.system() + " " + platform.release(),
            "python_version": platform.python_version(),
            "browser": ConfigManager.get("browser", "chromium"),
            "current_url": "N/A",
            "screenshot": "N/A",
            "video": "N/A",
            "trace": "N/A",
            "har": "N/A",
            "dom_snapshot": "N/A",
            "console_logs": [],
            "js_errors": [],
            "network_logs": []
        }
        
        attachments_dir = defect_dir / "attachments"
        attachments_dir.mkdir(parents=True, exist_ok=True)
        
        # 1. UI context collection
        if "page" in item.funcargs:
            page = item.funcargs["page"]
            try:
                evidence["current_url"] = page.url
                # Capture DOM HTML source
                dom_path = attachments_dir / "dom.html"
                with open(dom_path, "w", encoding="utf-8") as f:
                    f.write(page.content())
                evidence["dom_snapshot"] = "attachments/dom.html"
                
                # Screenshot strategy
                screenshot_path = defect_dir / "screenshot.png"
                page.screenshot(path=str(screenshot_path), full_page=True)
                evidence["screenshot"] = "screenshot.png"
            except Exception as e:
                logger.error(f"Failed to capture page evidence: {e}")

            # Automatic Verification evidence: console messages, uncaught JS errors, and failed
            # network requests captured live by conftest.py's page fixture listeners. Capped to
            # avoid ballooning defect evidence files on chatty pages.
            try:
                console_logs = getattr(page.context, "console_logs", [])
                if console_logs:
                    evidence["console_logs"] = console_logs[-50:]
                js_errors = getattr(page.context, "js_errors", [])
                if js_errors:
                    evidence["js_errors"] = js_errors[-50:]
                network_logs = getattr(page.context, "network_logs", [])
                failed_requests = [n for n in network_logs if n.get("status", 200) >= 400]
                if failed_requests:
                    evidence["network_logs"] = failed_requests[-50:]
            except Exception as e:
                logger.error(f"Failed to capture console/network verification evidence: {e}")
                
        # 2. Trace / Video references. This runs during the "call" phase report (see
        # pytest_runtest_makereport below) — the browser context that produces the trace/video
        # is still OPEN at this point (both only get finalized to disk once conftest.py's
        # browser_context fixture tears down, which happens afterward, in the "teardown" phase).
        # So the trace.zip/video file cannot be copied into the defect folder synchronously here
        # no matter what path is used. Record the location each will exist at instead — the real,
        # deterministic path for both (Playwright pre-assigns the video's filesystem path at page
        # creation time too, stashed onto item.video_path by conftest.py's page fixture) — and
        # conftest.py's browser_context teardown retroactively attaches the real files via
        # attach_deferred_evidence() below once they're actually finalized.
        run_dir = getattr(item, "run_dir", None)
        if run_dir:
            trace_path = Path(run_dir) / "playwright_trace.zip"
            evidence["trace"] = f"{trace_path} (attached once the test's context finishes tearing down)"
            # The HAR file (all network request/response detail Playwright records for the
            # context) finalizes at the same point as the video — attach it the same way.
            har_path = Path(run_dir) / "network.har"
            evidence["har"] = f"{har_path} (attached once the test's context finishes tearing down)"
        video_path = getattr(item, "video_path", None)
        if video_path:
            evidence["video"] = f"{video_path} (attached once the test's context finishes tearing down)"
                
        # 4. Extract API context
        api_evidence = {}
        if "api_context" in item.funcargs:
            api_evidence = {
                "api_tested": True,
                "endpoint": "Discovered from stack trace / test data"
            }
            
        evidence["api_details"] = api_evidence
        return evidence

class FailureClassificationEngine:
    @staticmethod
    def classify(exc_metadata: Dict[str, Any], evidence: Dict[str, Any] = None) -> Tuple[str, float, str]:
        exc_type = exc_metadata["exception_type"]
        exc_msg = exc_metadata["exception_message"]
        stack = exc_metadata["stack_trace"]

        # Rule engine
        exc_type_lower = exc_type.lower()
        exc_msg_lower = exc_msg.lower()
        stack_lower = stack.lower()

        if "assertionerror" in exc_type_lower:
            if any(k in exc_msg_lower or k in stack_lower for k in ["visible", "hidden", "timeout", "locator", "selector", "waiting for"]):
                return "Locator Issue", 0.90, "LOGIC"
            return "Application Bug", 0.90, "LOGIC"

        if any(k in exc_type_lower or k in exc_msg_lower for k in ["timeouterror", "timeout"]):
            if any(k in exc_msg_lower or k in stack_lower for k in ["waiting for selector", "locator", "element"]):
                # Failed network requests captured around the same failure point point to slow/
                # late responses rather than a broken locator — a more precise Timing Issue.
                network_logs = (evidence or {}).get("network_logs", [])
                if network_logs:
                    return "Timing Issue", 0.75, "LOGIC"
                return "Locator Issue", 0.85, "LOGIC"
            return "Infrastructure Issue", 0.80, "LOGIC"
            
        if any(k in exc_msg_lower or k in stack_lower for k in ["auth", "unauthorized", "forbidden", "401", "403", "jwt", "token", "login"]):
            return "Authentication Issue", 0.95, "LOGIC"
            
        if any(k in exc_msg_lower or k in stack_lower for k in ["500", "502", "503", "504", "internal server error", "bad gateway"]):
            return "Environment Issue", 0.90, "LOGIC"
            
        if any(k in exc_msg_lower or k in stack_lower for k in ["network", "disconnect", "connection refused", "socket"]):
            return "Network Issue", 0.85, "LOGIC"
            
        if any(k in exc_msg_lower or k in stack_lower for k in ["config", "configuration"]):
            return "Configuration Issue", 0.80, "LOGIC"

        # No pattern matched, but real uncaught JS errors were captured on the page during this
        # test — more specific than falling straight through to the AI/Unknown path.
        js_errors = (evidence or {}).get("js_errors", [])
        if js_errors:
            return "Unexpected Behaviour", 0.6, "LOGIC"

        # Fallback to AI
        agent = DefectAgent()
        prompt = f"""
        Analyze the following execution failure and classify it into one of these categories:
        - Application Bug
        - Automation Script Issue
        - Locator Issue
        - Environment Issue
        - Infrastructure Issue
        - Network Issue
        - Configuration Issue
        - Authentication Issue
        - Authorization Issue
        - Test Data Issue
        - Third-party Dependency Issue
        - Unknown

        Exception Type: {exc_type}
        Exception Message: {exc_msg}
        Stack Trace: {stack[:1500]}

        Provide your output as a JSON object with keys "classification" and "confidence".
        """
        try:
            resp = agent.call_gemini(prompt)
            if resp:
                match = re.search(r"({[\s\S]*})", resp)
                if match:
                    data = json.loads(match.group(1))
                    return data.get("classification", "Unknown"), float(data.get("confidence", 0.70)), "AI"
        except Exception:
            pass
            
        return "Unknown", 0.50, "LOGIC"

class RootCauseAnalysisEngine:
    @staticmethod
    def analyze(exc_metadata: Dict[str, Any], classification: str) -> Tuple[str, str, float, str]:
        exc_type = exc_metadata["exception_type"]
        exc_msg = exc_metadata["exception_message"]
        stack = exc_metadata["stack_trace"]
        
        # Rule engine
        exc_type_lower = exc_type.lower()
        exc_msg_lower = exc_msg.lower()
        stack_lower = stack.lower()
        
        if "assertionerror" in exc_type_lower:
            return (
                f"Application assertion failed: {exc_msg}",
                "Review application state, expected versus actual values, and verify behavior correctness.",
                0.85,
                "LOGIC"
            )
            
        if any(k in exc_type_lower or k in exc_msg_lower for k in ["timeouterror", "timeout"]):
            return (
                f"Page action or locator wait timed out: {exc_msg}",
                "Ensure locator is correct, DOM element is present and visible, or increase synchronization timeouts.",
                0.85,
                "LOGIC"
            )
            
        if any(k in exc_msg_lower or k in stack_lower for k in ["500", "502", "503", "504"]):
            return (
                "Server responded with a 5xx HTTP internal server error code.",
                "Inspect backend app logs / database connection pools to resolve server execution error.",
                0.90,
                "LOGIC"
            )
            
        # Fallback to AI
        agent = DefectAgent()
        prompt = f"""
        Analyze the following failure and provide Root Cause Analysis:
        Category: {classification}
        Exception Type: {exc_type}
        Exception Message: {exc_msg}
        Stack Trace: {stack[:1500]}

        Provide your output as a JSON object with keys:
        - "root_cause": Detailed root cause explanation.
        - "suggested_fix": Recommended steps to resolve.
        - "confidence": Float score between 0.0 and 1.0.
        """
        try:
            resp = agent.call_gemini(prompt)
            if resp:
                match = re.search(r"({[\s\S]*})", resp)
                if match:
                    data = json.loads(match.group(1))
                    return data.get("root_cause"), data.get("suggested_fix"), float(data.get("confidence", 0.70)), "AI"
        except Exception:
            pass
            
        return f"Unknown exception root cause: {exc_type}", "Review stack trace and logs to identify cause.", 0.50, "LOGIC"

class SeverityPredictionEngine:
    @staticmethod
    def predict(exc_metadata: Dict[str, Any]) -> Tuple[str, float, str]:
        module = exc_metadata["module"]
        test_name = exc_metadata["test_name"]
        
        module_lower = module.lower()
        name_lower = test_name.lower()
        
        # Check critical flows
        if any(k in module_lower or k in name_lower for k in ["payment", "checkout", "auth", "login", "reserve", "reservation"]):
            return "Critical", 0.90, "LOGIC"
            
        if any(k in module_lower or k in name_lower for k in ["search", "filter", "sort"]):
            return "Medium", 0.85, "LOGIC"
            
        if any(k in module_lower or k in name_lower for k in ["theme", "style", "ui", "footer"]):
            return "Low", 0.80, "LOGIC"
            
        return "High", 0.75, "LOGIC"

class PriorityPredictionEngine:
    @staticmethod
    def predict(severity: str) -> Tuple[str, float, str]:
        if severity == "Critical":
            return "P1", 0.90, "LOGIC"
        if severity == "High":
            return "P2", 0.85, "LOGIC"
        if severity == "Medium":
            return "P3", 0.80, "LOGIC"
        return "P4", 0.75, "LOGIC"

class DuplicateDetectionEngine:
    @staticmethod
    def detect(exc_metadata: Dict[str, Any], defects_dir: Path) -> Tuple[str, float, str]:
        open_dir = defects_dir / "open"
        if not open_dir.exists():
            return None, 0.0, "LOGIC"
            
        exc_type = exc_metadata["exception_type"]
        exc_msg = exc_metadata["exception_message"]
        
        for folder in open_dir.iterdir():
            if folder.is_dir() and folder.name.startswith("DF_"):
                meta_file = folder / "metadata.json"
                if meta_file.exists():
                    try:
                        with open(meta_file, "r") as f:
                            meta = json.load(f)
                        if meta.get("exception_type") == exc_type and (meta.get("exception_message")[:100] == exc_msg[:100] or exc_msg[:50] in meta.get("exception_message", "")):
                            return meta.get("defect_id"), 0.95, "LOGIC"
                    except Exception:
                        pass
        return None, 0.0, "LOGIC"

class DefectReportGenerator:
    @staticmethod
    def generate_markdown(defect_data: Dict[str, Any], output_path: Path):
        md = f"""# Defect Report: {defect_data['defect_id']} - {defect_data['summary']}

## 1. Executive Summary
*   **Defect ID**: {defect_data['defect_id']}
*   **Title**: {defect_data['summary']}
*   **Module**: {defect_data['module']}
*   **Feature**: {defect_data['feature']}
*   **Severity**: {defect_data['severity']}
*   **Priority**: {defect_data['priority']}
*   **Status**: {defect_data['status']}
*   **Occurrence Count**: {defect_data['occurrence_count']}
*   **Classification**: {defect_data['classification']} (Confidence: {defect_data['classification_confidence'] * 100:.1f}%, Source: {defect_data['classification_source']})

## 2. Root Cause Analysis
*   **Root Cause**: {defect_data['root_cause']}
*   **Suggested Fix**: {defect_data['suggested_fix']}
*   **RCA Confidence**: {defect_data['rca_confidence'] * 100:.1f}% (Source: {defect_data['rca_source']})

## 3. Environment & Telemetry
*   **Failed Test Case**: {defect_data['failed_test_case']}
*   **Execution Time**: {defect_data['execution_time']}
*   **Browser**: {defect_data['evidence'].get('browser', 'chromium')}
*   **OS**: {defect_data['evidence'].get('os', 'N/A')}
*   **URL**: {defect_data['evidence'].get('current_url', 'N/A')}

## 4. Evidence Attachments
*   **Screenshot**: [{defect_data['evidence'].get('screenshot', 'N/A')}]({defect_data['evidence'].get('screenshot', 'N/A')})
*   **Video**: [{defect_data['evidence'].get('video', 'N/A')}]({defect_data['evidence'].get('video', 'N/A')})
*   **Trace**: [{defect_data['evidence'].get('trace', 'N/A')}]({defect_data['evidence'].get('trace', 'N/A')})
*   **DOM Snapshot**: [{defect_data['evidence'].get('dom_snapshot', 'N/A')}]({defect_data['evidence'].get('dom_snapshot', 'N/A')})

## 5. Execution Stack Trace
```text
{defect_data['exception_type']}: {defect_data['exception_message']}
{defect_data['stack_trace']}
```
"""
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(md)

    @staticmethod
    def generate_excel(defect_data: Dict[str, Any], output_path: Path):
        try:
            import openpyxl
            from openpyxl.styles import Font, Alignment, PatternFill
            from openpyxl.utils import get_column_letter
            
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Defect Details"
            
            # Header Row
            headers = [
                "Defect ID", "Module", "Feature", "Test Case ID", "Scenario ID",
                "Summary", "Severity", "Priority", "Status", "Classification",
                "Root Cause", "Environment", "Browser", "Execution Date", "Assigned To",
                "Comments", "Confidence Score", "Related Defects", "Related Test Cases"
            ]
            
            for col_idx, h in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_idx, value=h)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                
            # Data Row
            row_data = [
                defect_data['defect_id'],
                defect_data['module'],
                defect_data['feature'],
                defect_data['failed_test_case'],
                defect_data.get('scenario_id', 'N/A'),
                defect_data['summary'],
                defect_data['severity'],
                defect_data['priority'],
                defect_data['status'],
                defect_data['classification'],
                defect_data['root_cause'],
                defect_data['evidence'].get('os', 'N/A'),
                defect_data['evidence'].get('browser', 'chromium'),
                defect_data['execution_time'],
                "",
                defect_data.get('comments', ''),
                f"{defect_data['classification_confidence'] * 100:.1f}%",
                ", ".join(defect_data.get('related_defects', [])),
                ", ".join(defect_data.get('related_test_cases', []))
            ]
            
            for col_idx, val in enumerate(row_data, 1):
                cell = ws.cell(row=2, column=col_idx, value=val)
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                
            # Formatting
            ws.row_dimensions[1].height = 25
            ws.row_dimensions[2].height = 60
            
            # Auto width
            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 40)
                
            ws.freeze_panes = "A2"
            wb.save(output_path)
        except Exception as e:
            logger.error(f"Failed to generate Excel report: {e}")

    @staticmethod
    def generate_html(defect_data: Dict[str, Any], output_path: Path):
        html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Defect Report - {defect_data['defect_id']}</title>
    <style>
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; margin: 0; padding: 20px; background-color: #f4f7f6; color: #333; }}
        .container {{ max-width: 1100px; margin: 0 auto; background: #fff; padding: 30px; border-radius: 8px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
        .header {{ border-bottom: 2px solid #1F497D; padding-bottom: 15px; margin-bottom: 25px; display: flex; justify-content: space-between; align-items: center; }}
        h1, h2 {{ margin: 0; color: #1F497D; }}
        .badge {{ background-color: #1F497D; color: #fff; padding: 6px 12px; border-radius: 20px; font-size: 14px; font-weight: bold; }}
        .severity-critical {{ background-color: #d9534f; }}
        .severity-high {{ background-color: #f0ad4e; }}
        .grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 25px; }}
        .card {{ background: #f9f9f9; padding: 15px; border-radius: 6px; border-left: 4px solid #1F497D; }}
        .card.severity {{ border-left-color: #d9534f; }}
        .card h3 {{ margin-top: 0; color: #555; font-size: 16px; }}
        .card p {{ margin: 5px 0 0 0; font-size: 15px; font-weight: 500; }}
        pre {{ background: #272822; color: #f8f8f2; padding: 15px; border-radius: 6px; overflow-x: auto; font-size: 14px; line-height: 1.5; }}
        .evidence-links a {{ display: inline-block; margin-right: 15px; background: #eaeaea; padding: 8px 15px; border-radius: 4px; text-decoration: none; color: #333; font-weight: 500; }}
        .evidence-links a:hover {{ background: #dfdfdf; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <div>
                <h1>{defect_data['defect_id']}</h1>
                <p style="margin: 5px 0 0 0; color: #777;">{defect_data['summary']}</p>
            </div>
            <span class="badge severity-{defect_data['severity'].lower()}">{defect_data['severity']} Severity</span>
        </div>
        
        <div class="grid">
            <div class="card">
                <h3>Classification</h3>
                <p>{defect_data['classification']} (Confidence: {defect_data['classification_confidence']*100:.1f}%)</p>
            </div>
            <div class="card">
                <h3>Priority</h3>
                <p>{defect_data['priority']}</p>
            </div>
            <div class="card" style="grid-column: span 2;">
                <h3>Root Cause</h3>
                <p>{defect_data['root_cause']}</p>
            </div>
            <div class="card" style="grid-column: span 2;">
                <h3>Suggested Fix</h3>
                <p>{defect_data['suggested_fix']}</p>
            </div>
        </div>

        <h2>Evidence & Context</h2>
        <div class="evidence-links" style="margin: 15px 0 25px 0;">
            <a href="{defect_data['evidence'].get('screenshot', '#')}" target="_blank">View Screenshot</a>
            <a href="{defect_data['evidence'].get('video', '#')}" target="_blank">Play Video</a>
            <a href="{defect_data['evidence'].get('trace', '#')}" target="_blank">Download Trace</a>
            <a href="{defect_data['evidence'].get('dom_snapshot', '#')}" target="_blank">DOM Source</a>
        </div>

        <h2>Exception Trace</h2>
        <pre><code>{defect_data['exception_type']}: {defect_data['exception_message']}
{defect_data['stack_trace']}</code></pre>
    </div>
</body>
</html>
"""
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html)

class DefectDashboard:
    @staticmethod
    def generate(defects_dir: Path):
        """Compiles defect metadata into central Excel & HTML dashboards."""
        defects = []
        for status_folder in ["open", "resolved", "duplicate", "rejected", "known"]:
            status_dir = defects_dir / status_folder
            if status_dir.exists():
                for folder in status_dir.iterdir():
                    if folder.is_dir() and folder.name.startswith("DF_"):
                        meta_file = folder / "metadata.json"
                        if meta_file.exists():
                            try:
                                with open(meta_file, "r") as f:
                                    defects.append(json.load(f))
                            except Exception:
                                pass
                                
        # Sort by Defect ID
        defects.sort(key=lambda d: d.get("defect_id", ""))
        
        # 1. Excel Dashboard
        try:
            import openpyxl
            from openpyxl.styles import Font, Alignment, PatternFill
            from openpyxl.utils import get_column_letter
            
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "Defect Dashboard"
            
            headers = [
                "Defect ID", "Summary", "Module", "Feature", "Severity", "Priority",
                "Classification", "Status", "Created Date", "Last Updated", 
                "Occurrence Count", "Root Cause", "Confidence"
            ]
            
            for col_idx, h in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col_idx, value=h)
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill(start_color="1F497D", end_color="1F497D", fill_type="solid")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                
            for row_idx, d in enumerate(defects, 2):
                row_data = [
                    d.get("defect_id"),
                    d.get("summary"),
                    d.get("module"),
                    d.get("feature"),
                    d.get("severity"),
                    d.get("priority"),
                    d.get("classification"),
                    d.get("status"),
                    d.get("created_date"),
                    d.get("last_updated"),
                    d.get("occurrence_count", 1),
                    d.get("root_cause"),
                    f"{d.get('classification_confidence', 0) * 100:.1f}%"
                ]
                for col_idx, val in enumerate(row_data, 1):
                    cell = ws.cell(row=row_idx, column=col_idx, value=val)
                    cell.alignment = Alignment(vertical="center", wrap_text=True)
                    
            ws.row_dimensions[1].height = 25
            for row in range(2, len(defects) + 2):
                ws.row_dimensions[row].height = 20
                
            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = min(max(max_len + 3, 12), 40)
                
            ws.freeze_panes = "A2"
            wb.save(defects_dir / "defect_dashboard.xlsx")
        except Exception as e:
            logger.error(f"Failed to generate Excel dashboard: {e}")
            
        # 2. HTML Dashboard
        try:
            rows_html = ""
            for d in defects:
                rows_html += f"""
                <tr>
                    <td><a href="{d['status'].lower()}/{d['defect_id']}/defect.html" target="_blank">{d['defect_id']}</a></td>
                    <td>{d['summary']}</td>
                    <td>{d['module']}</td>
                    <td>{d['feature']}</td>
                    <td class="severity-{d['severity'].lower()}">{d['severity']}</td>
                    <td>{d['priority']}</td>
                    <td>{d['classification']}</td>
                    <td><span class="status-badge status-{d['status'].lower()}">{d['status']}</span></td>
                    <td>{d['created_date']}</td>
                    <td>{d['occurrence_count']}</td>
                </tr>
                """
                
            html = f"""<!DOCTYPE html>
<html>
<head>
    <title>Defect Dashboard</title>
    <style>
        body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #f4f7f6; margin: 0; padding: 25px; }}
        h1 {{ color: #1F497D; margin-bottom: 20px; }}
        table {{ width: 100%; border-collapse: collapse; background: #fff; border-radius: 8px; overflow: hidden; box-shadow: 0 4px 6px rgba(0,0,0,0.1); }}
        th, td {{ padding: 12px 15px; text-align: left; border-bottom: 1px solid #ddd; }}
        th {{ background-color: #1F497D; color: white; text-transform: uppercase; font-size: 14px; }}
        tr:hover {{ background-color: #f1f5f9; }}
        a {{ color: #1F497D; font-weight: bold; text-decoration: none; }}
        a:hover {{ text-decoration: underline; }}
        .status-badge {{ padding: 4px 8px; border-radius: 12px; font-size: 12px; font-weight: bold; }}
        .status-new {{ background-color: #d9534f; color: #fff; }}
        .status-open {{ background-color: #f0ad4e; color: #fff; }}
        .status-resolved {{ background-color: #5cb85c; color: #fff; }}
        .severity-critical {{ color: #d9534f; font-weight: bold; }}
        .severity-high {{ color: #f0ad4e; font-weight: bold; }}
    </style>
</head>
<body>
    <h1>Enterprise Defect Dashboard</h1>
    <table>
        <thead>
            <tr>
                <th>Defect ID</th>
                <th>Summary</th>
                <th>Module</th>
                <th>Feature</th>
                <th>Severity</th>
                <th>Priority</th>
                <th>Classification</th>
                <th>Status</th>
                <th>Created Date</th>
                <th>Occurrences</th>
            </tr>
        </thead>
        <tbody>
            {rows_html}
        </tbody>
    </table>
</body>
</html>
"""
            with open(defects_dir / "defect_dashboard.html", "w", encoding="utf-8") as f:
                f.write(html)
        except Exception as e:
            logger.error(f"Failed to generate HTML dashboard: {e}")

class DefectManager:
    _lock = threading.Lock()

    @classmethod
    def get_next_id(cls, defects_dir: Path) -> str:
        """Finds next sequential defect ID."""
        pattern = re.compile(r"^DF_(\d+)$")
        max_id = 0
        for status_folder in ["open", "resolved", "duplicate", "rejected", "known"]:
            status_dir = defects_dir / status_folder
            if status_dir.exists():
                for folder in status_dir.iterdir():
                    if folder.is_dir():
                        match = pattern.match(folder.name)
                        if match:
                            max_id = max(max_id, int(match.group(1)))
        return f"DF_{max_id + 1:06d}"

    @classmethod
    def process_failure(cls, item, call, rep):
        """Main orchestrator entrypoint to handle failure and output defect report."""
        if not ConfigManager.get("defect_management.enabled", True):
            return
            
        with cls._lock:
            try:
                defects_dir = Path("artifacts/defects")
                defects_dir.mkdir(parents=True, exist_ok=True)
                
                # 1. Detection
                exc_metadata = FailureDetectionEngine.detect(item, call, rep)
                
                # 2. Duplicate Check
                duplicate_id, dup_confidence, dup_source = DuplicateDetectionEngine.detect(exc_metadata, defects_dir)
                
                if duplicate_id:
                    cls._handle_recurring_defect(duplicate_id, exc_metadata, defects_dir, item, call, rep)
                    return
                    
                # 3. Create new defect ID
                defect_id = cls.get_next_id(defects_dir)
                defect_dir = defects_dir / "open" / defect_id
                defect_dir.mkdir(parents=True, exist_ok=True)

                # Lets conftest.py's browser_context teardown find this defect afterward, once
                # the trace/video files are actually finalized, and retroactively attach them
                # (see attach_deferred_evidence() below).
                item.pending_defect_dir = str(defect_dir)

                # 4. Evidence collection
                evidence = EvidenceCollectionEngine.collect(item, call, rep, defect_dir)
                
                # 5. Classification
                classification, class_conf, class_src = FailureClassificationEngine.classify(exc_metadata, evidence)
                
                # 6. RCA
                root_cause, suggested_fix, rca_conf, rca_src = RootCauseAnalysisEngine.analyze(exc_metadata, classification)
                
                # 7. Severity & Priority
                severity, sev_conf, sev_src = SeverityPredictionEngine.predict(exc_metadata)
                priority, pri_conf, pri_src = PriorityPredictionEngine.predict(severity)
                
                # Metadata dictionary
                defect_data = {
                    "defect_id": defect_id,
                    "summary": f"{exc_metadata['exception_type']} on {exc_metadata['feature']} flow",
                    "module": exc_metadata["module"],
                    "feature": exc_metadata["feature"],
                    "failed_test_case": exc_metadata["test_name"],
                    "scenario_id": exc_metadata["parameters"].get("test_case_id", "N/A"),
                    "execution_time": exc_metadata["timestamp"],
                    "created_date": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "last_updated": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "severity": severity,
                    "priority": priority,
                    "status": "New",
                    "classification": classification,
                    "classification_confidence": class_conf,
                    "classification_source": class_src,
                    "root_cause": root_cause,
                    "suggested_fix": suggested_fix,
                    "rca_confidence": rca_conf,
                    "rca_source": rca_src,
                    "exception_type": exc_metadata["exception_type"],
                    "exception_message": exc_metadata["exception_message"],
                    "stack_trace": exc_metadata["stack_trace"],
                    "occurrence_count": 1,
                    "evidence": evidence,
                    "related_defects": [],
                    "related_test_cases": [exc_metadata["test_name"]]
                }
                
                # HITL logic checkpoint if enabled
                if ConfigManager.get("defect_management.hitl.enabled", False):
                    defect_data["status"] = "Pending Review"
                    
                # Save metadata
                with open(defect_dir / "metadata.json", "w") as f:
                    json.dump(defect_data, f, indent=4)
                    
                # Generate reports
                DefectReportGenerator.generate_markdown(defect_data, defect_dir / "defect.md")
                DefectReportGenerator.generate_excel(defect_data, defect_dir / "defect.xlsx")
                DefectReportGenerator.generate_html(defect_data, defect_dir / "defect.html")
                
                # Timeline
                timeline = [{
                    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "event": "Defect detected and created",
                    "user": "System"
                }]
                with open(defect_dir / "timeline.json", "w") as f:
                    json.dump(timeline, f, indent=4)
                    
                # Rebuild dashboard
                DefectDashboard.generate(defects_dir)
                
                logger.info(f"Successfully processed failure. Created defect {defect_id} under artifacts/defects/open/")
            except Exception as e:
                logger.error(f"Failed to orchestrate failure detection: {e}", exc_info=True)

    @classmethod
    def attach_deferred_evidence(cls, defect_dir: Path, file_updates: Dict[str, Path]) -> None:
        """
        Copies trace/video files into an already-created defect folder once they've actually
        been finalized to disk, and refreshes the generated reports to reflect the real paths
        instead of the "attached once..." placeholder text written at defect-creation time.

        Called from conftest.py's browser_context fixture teardown, after context.close() —
        see EvidenceCollectionEngine.collect()'s comment on why the files can't be copied
        synchronously at defect-creation time (the browser context that produces them is still
        open at that point in the pytest hook lifecycle).
        """
        metadata_path = defect_dir / "metadata.json"
        if not metadata_path.exists():
            return
        try:
            with open(metadata_path, "r", encoding="utf-8") as f:
                defect_data = json.load(f)
            evidence = defect_data.setdefault("evidence", {})
            attached_any = False
            dest_names = {"trace": "trace.zip", "video": "video.webm", "har": "network.har"}
            for key, src_path in file_updates.items():
                src_path = Path(src_path)
                if not src_path.exists():
                    continue
                dest_name = dest_names.get(key, src_path.name)
                dest_path = defect_dir / dest_name
                shutil.copy(str(src_path), str(dest_path))
                evidence[key] = dest_name
                attached_any = True

            if not attached_any:
                return

            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(defect_data, f, indent=4)

            DefectReportGenerator.generate_markdown(defect_data, defect_dir / "defect.md")
            DefectReportGenerator.generate_excel(defect_data, defect_dir / "defect.xlsx")
            DefectReportGenerator.generate_html(defect_data, defect_dir / "defect.html")
            logger.info(f"Attached deferred trace/video evidence to '{defect_dir}'.")
        except Exception as e:
            logger.error(f"Failed to attach deferred evidence for '{defect_dir}': {e}")

    @classmethod
    def _handle_recurring_defect(cls, defect_id: str, exc_metadata: Dict[str, Any], defects_dir: Path, item, call, rep):
        """Updates occurrence count and appends context for recurring defect."""
        defect_dir = defects_dir / "open" / defect_id
        meta_file = defect_dir / "metadata.json"
        
        if not meta_file.exists():
            return
            
        try:
            with open(meta_file, "r") as f:
                d = json.load(f)
                
            d["occurrence_count"] = d.get("occurrence_count", 1) + 1
            d["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            
            # Save occurrence evidence
            occurrence_idx = d["occurrence_count"]
            occurrence_dir = defect_dir / "attachments" / f"occurrence_{occurrence_idx}"
            occurrence_dir.mkdir(parents=True, exist_ok=True)
            
            evidence = EvidenceCollectionEngine.collect(item, call, rep, occurrence_dir)
            d["related_test_cases"] = list(set(d.get("related_test_cases", []) + [exc_metadata["test_name"]]))
            
            # Save updated metadata
            with open(meta_file, "w") as f:
                json.dump(d, f, indent=4)
                
            # Update timeline
            timeline_file = defect_dir / "timeline.json"
            timeline = []
            if timeline_file.exists():
                try:
                    with open(timeline_file, "r") as f:
                        timeline = json.load(f)
                except Exception:
                    pass
            timeline.append({
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "event": f"Recurring failure occurrence #{occurrence_idx}",
                "user": "System"
            })
            with open(timeline_file, "w") as f:
                json.dump(timeline, f, indent=4)
                
            # Rebuild reports
            DefectReportGenerator.generate_markdown(d, defect_dir / "defect.md")
            DefectReportGenerator.generate_excel(d, defect_dir / "defect.xlsx")
            DefectReportGenerator.generate_html(d, defect_dir / "defect.html")
            
            # Rebuild dashboard
            DefectDashboard.generate(defects_dir)
            
            logger.info(f"Recurring failure matching defect {defect_id} detected. Incremented occurrence count to {occurrence_idx}.")
        except Exception as e:
            logger.error(f"Failed to handle recurring defect {defect_id}: {e}")

    @classmethod
    def package_evidence(cls):
        """Compiles all defect screenshots, videos, traces, HTML reports, and Excel sheets into an evidence package."""
        defects_dir = Path("artifacts/defects")
        if not defects_dir.exists():
            return
        
        package_dir = defects_dir / "evidence_packages"
        package_dir.mkdir(parents=True, exist_ok=True)
        
        # Look for open defects
        open_dir = defects_dir / "open"
        if not open_dir.exists():
            return
            
        for folder in open_dir.iterdir():
            if folder.is_dir() and folder.name.startswith("DF_"):
                defect_id = folder.name
                dest_defect_package = package_dir / defect_id
                dest_defect_package.mkdir(parents=True, exist_ok=True)
                
                # Copy metadata, HTML/Excel/Markdown reports, screenshots, videos, traces
                for item in folder.iterdir():
                    if item.is_file():
                        shutil.copy2(str(item), str(dest_defect_package / item.name))
                    elif item.is_dir() and item.name == "attachments":
                        dest_attachments = dest_defect_package / "attachments"
                        if dest_attachments.exists():
                            shutil.rmtree(dest_attachments)
                        shutil.copytree(str(item), str(dest_attachments))
        
        # Generate a zip of the entire open defects folder for easy download/sharing
        shutil.make_archive(str(defects_dir / "all_defects_evidence"), 'zip', str(open_dir))
        logger.info(f"Successfully packaged all defect evidence under artifacts/defects/evidence_packages/ and created all_defects_evidence.zip")
