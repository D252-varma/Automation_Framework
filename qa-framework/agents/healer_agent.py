from agents.base_agent import BaseAgent
from typing import Dict, Any, Optional

class HealerAgent(BaseAgent):
    """
    Analyzes test failures (logs, stack traces, and element structures)
    and suggests/applies patches to test scripts, locators, and configurations.
    """

    def __init__(self):
        super().__init__(
            name="Self-Healing AI Agent",
            constitutions=["testing", "automation", "review", "ai-agent"]
        )

    def execute(self, failure_details: Dict[str, Any]) -> Dict[str, Any]:
        """
        Diagnoses a test failure and returns recommended recovery actions.
        
        Args:
            failure_details: A dictionary containing 'test_name', 'failure_message',
                             'stack_trace', and optionally 'page_source' and
                             'recovery_history' (mid-test recovery attempts recorded by
                             RecoveryEngine during the failing run, if any).
        """
        system_prompt = self.get_system_prompt(
            "Your job is to diagnose test failures and suggest repairs complying with the automation guidelines."
        )

        test_name = failure_details.get("test_name", "UnknownTest")
        error_msg = failure_details.get("failure_message", "")
        stack_trace = failure_details.get("stack_trace", "")
        recovery_history = failure_details.get("recovery_history") or []
        combined = f"{error_msg}\n{stack_trace}"
        combined_lower = combined.lower()

        diagnosis, action_plan = self._classify_failure(combined_lower)

        if recovery_history:
            # RecoveryEngine already fought through these mid-test before the run ultimately
            # failed — surface them so the diagnosis reflects what was already tried instead
            # of re-suggesting it, and note when in-test recovery masked the problem until now.
            attempted_categories = ", ".join(sorted({entry.get("category", "Unknown") for entry in recovery_history}))
            diagnosis += (
                f" Note: {len(recovery_history)} mid-test recovery attempt(s) were made before this failure "
                f"(categories: {attempted_categories}) — see 'recovery_attempts' for details."
            )

        repair_suggestion = {
            "test_name": test_name,
            "diagnosis": diagnosis,
            "recommended_actions": action_plan,
            "recovery_attempts": recovery_history,
            "proposed_repository_patch": {
                "file": "element_repository/login_page.json",
                "locator": "login_button",
                "original": "locator('#login')",
                "suggested": "get_by_role('button', name='Login')"
            } if "login" in test_name.lower() else None
        }

        return {
            "status": "success",
            "agent": self.name,
            "system_prompt_preview": system_prompt[:300] + "...",
            "output": repair_suggestion
        }

    def _classify_failure(self, combined_lower: str) -> tuple:
        """Maps a failure message/stack trace to a deterministic diagnosis and recovery
        plan. Checked most-specific-first so patterns that share vocabulary with generic
        Timeout/AssertionError text (e.g. a navigation timeout) still get their more
        precise category instead of falling through to the generic one.
        """
        # 1. Sync/Async architecture mismatch — deterministic, framework-level bug rather
        # than a flaky test. Almost always means a test or fixture started a second
        # Playwright driver (e.g. its own `sync_playwright()`) instead of using the
        # framework's BrowserManager-backed `page`/`browser_context` fixtures.
        if "sync api inside the asyncio loop" in combined_lower or (
            "sync api" in combined_lower and "asyncio" in combined_lower
        ):
            return (
                "Sync/Async architecture conflict: Playwright's Sync API was invoked while an asyncio event loop "
                "was already running in the same thread. This happens when a test defines its own browser-launching "
                "fixture (a second `sync_playwright()`) instead of reusing the framework's `page`/`browser_context` "
                "fixtures, which already own the single Playwright driver instance via BrowserManager.",
                [
                    "Remove any test-local `sync_playwright()` / `browser.launch()` / `new_context()` calls.",
                    "Update the test to accept the framework's `page` (and `browser_context` if session state must "
                    "be persisted) fixtures from conftest.py instead of a custom fixture.",
                    "Regenerate the script via AutomationAgent so it follows the compliant schema in "
                    "constitutions/test_script_generation.md.",
                ],
            )

        # 2. Browser/context/page closed unexpectedly.
        if "target page, context or browser has been closed" in combined_lower or (
            "browser has been closed" in combined_lower
        ) or "connection closed" in combined_lower:
            return (
                "Closed browser: the browser, context, or page was closed while the test was still interacting "
                "with it — likely a crash, an out-of-memory kill, or a prior step explicitly closing the context.",
                [
                    "Check for an earlier EILBrowserCrashError or crash-recovery log entry in the same run.",
                    "Verify no other code path (a fixture teardown, a parallel worker) closed the shared context early.",
                    "Re-run in headed mode with tracing to observe the point of closure.",
                ],
            )

        # 3. Detached frame / destroyed execution context.
        if "execution context was destroyed" in combined_lower or "frame was detached" in combined_lower or (
            "detached" in combined_lower and "frame" in combined_lower
        ):
            return (
                "Detached frame: the DOM frame the locator/action targeted was removed or replaced (typically a "
                "full page navigation or an SPA route change) mid-interaction.",
                [
                    "Add an explicit `page.wait_for_load_state()` / navigation wait before the interaction that failed.",
                    "Re-resolve the locator after navigation instead of reusing a handle captured before the frame changed.",
                ],
            )

        # 4. WAF / bot-protection block.
        if any(m in combined_lower for m in [
            "waf", "captcha", "access denied", "blocked by", "cloudflare", "are you a robot", "unusual traffic",
            "403 forbidden", "forbidden",
        ]):
            return (
                "WAF block: the target site's bot/anti-automation protection (WAF, CAPTCHA, or rate limiting) "
                "intercepted the request instead of serving the real page.",
                [
                    "Confirm the run isn't tripping rate limits (reduce parallel_workers or add pacing).",
                    "Verify the browser_profile (user agent, headers, headless flag) still resembles a real browser.",
                    "This may be an environment condition rather than a test defect — do not silently retry past it.",
                ],
            )

        # 5. DNS failure.
        if any(m in combined_lower for m in [
            "err_name_not_resolved", "err_internet_disconnected", "getaddrinfo", "name or service not known",
        ]):
            return (
                "DNS failure: the target hostname could not be resolved, or there is no network connectivity from "
                "the execution host.",
                [
                    "Verify the configured base_url/hostname is correct and reachable from this environment.",
                    "Check the execution host's network/DNS/VPN configuration before re-running.",
                ],
            )

        # 6. Navigation failure (distinct from a generic network blip: this happens during
        # page.goto()/frame navigation specifically).
        if any(m in combined_lower for m in [
            "err_http2_protocol_error", "err_connection_", "err_aborted", "navigation failed", "err_too_many_redirects",
        ]):
            return (
                "Navigation failure: the browser could not complete navigation to the target URL (protocol error, "
                "connection reset, redirect loop, or aborted load).",
                [
                    "Retry navigation once with a fresh context — protocol errors are often transient.",
                    "Confirm the environment validation step (accessibility checker) passed for this target before "
                    "execution continued; if it flagged the same host as unreachable, stop the run instead of proceeding.",
                    "Check whether the target requires HTTP/1.1 or has TLS/CDN issues from this network.",
                ],
            )

        # 7. Generic network failure (not navigation-specific — a mid-test fetch/XHR failed).
        if any(m in combined_lower for m in [
            "net::err_", "econnrefused", "econnreset", "socket hang up", "connection refused",
        ]):
            return (
                "Network failure: a request made during the test (page load or background XHR/fetch) failed at the "
                "network layer.",
                [
                    "Check artifacts/network_intelligence/observed_api_documentation.md for the failing endpoint.",
                    "Confirm the target service/environment was healthy at execution time.",
                ],
            )

        # 8. Locator missing / element not visible.
        if "no element found" in combined_lower or "not visible" in combined_lower or "strict mode violation" in combined_lower:
            return (
                "Locator mismatch / element visibility issue.",
                [
                    "Trigger SEDE scan to capture the latest DOM and regenerate page locators.",
                    "Review fallback selectors in the element repository.",
                ],
            )

        # 9. Generic timeout (checked after the more specific timeout-adjacent categories above).
        if "timeouterror" in combined_lower or "waiting for" in combined_lower or "timeout" in combined_lower:
            return (
                "Timeout waiting for element. This could be due to locator drift or slow page rendering.",
                [
                    "Verify if the selector exists under a different CSS class or layout.",
                    "Increase explicit wait timeout in configuration or switch to an event-based wait.",
                ],
            )

        # 10. Assertion failure.
        if "assertionerror" in combined_lower:
            return (
                "Assertion failure: expected outcome did not match actual application behavior.",
                [
                    "Check for recent changes to business rules or API payloads.",
                    "If UI layout changed, verify if assertion text matches the new elements.",
                ],
            )

        return "Unrecognized failure pattern. Requires developer inspection.", []
