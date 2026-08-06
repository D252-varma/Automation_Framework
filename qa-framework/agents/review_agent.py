import ast
import json
import os
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any, List


class ReviewAgent(BaseAgent):
    """
    Performs automated code reviews on generated test scripts and test cases,
    validating adherence to design patterns, security rules, and code cleanliness.
    """

    def __init__(self, context=None):
        super().__init__(
            name="Quality Assurance Review Agent",
            constitutions=["review", "security", "ai-agent"],
            context=context,
        )

    def execute(self, code_to_review: str) -> Dict[str, Any]:
        """
        Audits code and returns feedback/compliance reports. Used as a real HITL/CI quality
        gate (orchestrator.py "Script Review & Quality Audit" stage), so it must actually
        inspect `code_to_review` rather than return a fixed pass/fail.
        """
        system_prompt = self.get_system_prompt(
            "Your job is to audit test scripts for compliance with coding standards, security rules, and best practices."
        )

        review_results = None
        if os.environ.get("GEMINI_API_KEY") and code_to_review:
            review_results = self._review_with_llm(code_to_review, system_prompt)

        if review_results is None:
            review_results = self._review_statically(code_to_review)

        return {
            "status": "success",
            "agent": self.name,
            "system_prompt_preview": system_prompt[:300] + "...",
            "output": review_results
        }

    def _review_with_llm(self, code_to_review: str, system_prompt: str) -> Dict[str, Any]:
        prompt = (
            "Review the following generated Playwright/pytest test script for: adherence to the "
            "Page Object Model (no raw locators or direct Playwright calls in the test body), "
            "hardcoded sleeps, missing assertions, bare except clauses, and hardcoded secrets.\n\n"
            f"```python\n{code_to_review}\n```\n\n"
            "Respond with ONLY a JSON object: "
            '{"status": "APPROVED"|"NEEDS_REVISION", "score": <0-100 int>, '
            '"violations": [<strings>], "comments": [<strings>]}'
        )
        try:
            response = self.call_gemini(prompt, system_prompt)
            if not response:
                return None
            match = re.search(r"({[\s\S]*})", response)
            if not match:
                return None
            data = json.loads(match.group(1))
            if "status" not in data or "violations" not in data:
                return None
            return data
        except Exception as e:
            print(f"[Review Agent] LLM review failed, falling back to static checks: {e}")
            return None

    def _review_statically(self, code_to_review: str) -> Dict[str, Any]:
        """Offline fallback: real static checks instead of a hardcoded pass, so a broken or
        non-compliant generated script is actually caught when no LLM is available."""
        violations: List[str] = []
        comments: List[str] = []

        if not code_to_review or not code_to_review.strip():
            return {
                "status": "NEEDS_REVISION",
                "score": 0,
                "violations": ["Script content is empty."],
                "comments": [],
            }

        try:
            tree = ast.parse(code_to_review)
        except SyntaxError as e:
            return {
                "status": "NEEDS_REVISION",
                "score": 0,
                "violations": [f"Script fails to parse: {e}"],
                "comments": [],
            }

        # Raw locators / direct Playwright page calls in the test body bypass the POM layer.
        raw_locator_pattern = re.compile(r"\bpage\.(locator|click|fill|get_by_\w+)\s*\(")
        raw_hits = raw_locator_pattern.findall(code_to_review)
        if raw_hits:
            violations.append(
                f"Found {len(raw_hits)} direct `page.*` call(s) in the test body — locators should "
                "be resolved through a Page Object (POM), not called raw from the test."
            )
        else:
            comments.append("No raw locators detected outside the Page Object layer.")

        # Hardcoded sleeps hide real waits and cause flakiness.
        sleep_hits = re.findall(r"\btime\.sleep\s*\(|\.wait_for_timeout\s*\(\s*\d{4,}\s*\)", code_to_review)
        if sleep_hits:
            violations.append(f"Found {len(sleep_hits)} hardcoded sleep/large fixed-timeout call(s).")
        else:
            comments.append("No hardcoded sleeps found.")

        # A test with no assertions doesn't actually verify anything. Assertions may be inline
        # (`assert`, `expect(...)`) or delegated to a validator helper (this project's
        # ApiValidator/EIL wrap `assert` internally, e.g. `validator.validate_status_code(...)`).
        has_assertion = bool(re.search(r"\bassert\b|\bexpect\(|\.validate\w*\(", code_to_review))
        if not has_assertion:
            violations.append("No `assert` or `expect(...)` calls found — test does not verify any outcome.")

        # Bare excepts can silently swallow real failures.
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                violations.append("Bare `except:` clause found — failures may be silently swallowed.")
                break

        # Obvious hardcoded secrets/credentials committed directly in the script.
        if re.search(r"password\s*=\s*['\"](?!.*ConfigManager)[^'\"]{3,}['\"]", code_to_review, re.IGNORECASE):
            violations.append("Possible hardcoded credential literal — use ConfigManager.get_credential() instead.")

        critical_violations = [v for v in violations if "fails to parse" in v or "empty" in v or "No `assert`" in v or "credential" in v]
        score = max(0, 100 - 15 * len(violations))
        if critical_violations:
            status = "NEEDS_REVISION"
        elif violations:
            status = "APPROVED_WITH_WARNINGS"
        else:
            status = "APPROVED"

        return {
            "status": status,
            "score": score,
            "violations": violations,
            "comments": comments,
        }
