from playwright.sync_api import Page
from core.defect_classifier import DefectClassifier
from core.locator_tracker import LocatorTracker
from core.retry_manager import RetryManager

class RecoveryEngine:
    # Dynamic ARIA overlay and dismiss selectors matching modals/popups generically
    POPUP_DISMISS_SELECTORS = [
        "[role='dialog'] button[aria-label*='close' i]",
        "[role='dialog'] button:has-text('×')",
        "[role='dialog'] button",
        "[aria-modal='true'] button",
        "[role='alertdialog'] button",
        "button[aria-label*='close' i]",
        "button[title*='close' i]",
        "[data-testid*='close' i]",
        "[data-testid='modalClose']",
    ]

    _recovery_history = []

    @classmethod
    def get_recovery_history(cls):
        """Returns the list of mid-test recovery attempts recorded during the session."""
        return cls._recovery_history

    @classmethod
    def clear_recovery_history(cls):
        """Clears recorded recovery attempts."""
        cls._recovery_history.clear()



    @classmethod
    def attempt_recovery(cls, page: Page, error: Exception, element_name: str, locator_str: str, action_fn) -> bool:
        """
        Attempts to recover from an interaction failure based on intelligent classification.
        Returns True if recovery succeeded and action_fn completed successfully, False otherwise.
        """
        classification = DefectClassifier.classify(error, element_name, locator_str, page)
        category = classification["category"]

        cls._recovery_history.append({
            "element": element_name,
            "category": category,
            "cause": classification["cause"],
            "locator": locator_str,
            "fix": classification["fix"]
        })

        print(f"[Recovery Engine] Failure detected on '{element_name}'. Category: '{category}'. Cause: {classification['cause']}")
        print(f"[Recovery Engine] Suggestion: {classification['fix']}")

        if category == "Popup / Error Dialog Obstruction":
            # Strategy 1: Dismiss obstructing overlay/popups
            for selector in cls.POPUP_DISMISS_SELECTORS:
                try:
                    elem = page.locator(selector).first
                    if elem.is_visible():
                        print(f"[Recovery Engine] Strategy: Dismissing obstructing popup via '{selector}'...")
                        elem.click()
                        page.wait_for_timeout(1000)
                        # Retry the action
                        action_fn()
                        print(f"[Recovery Engine] Recovery SUCCESSFUL after popup dismissal.")
                        cls._remember_popup_selector(selector)
                        return True
                except Exception:
                    pass

        elif category == "Network / Server Error":
            # Strategy 2: Page reload for server/network errors, retried a couple of times since a
            # single reload can land on the same transient error.
            try:
                def _reload_and_act():
                    print(f"[Recovery Engine] Strategy: Reloading page due to server/network error...")
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(2000)
                    return action_fn()

                RetryManager.retry_on_exception(_reload_and_act, retries=2, delay_s=1.5)
                print(f"[Recovery Engine] Recovery SUCCESSFUL after page reload.")
                return True
            except Exception:
                pass

        elif category == "Timing Issue":
            # Strategy 3: The element is present but was just slow to become interactable —
            # poll instead of a single immediate retry.
            try:
                RetryManager.retry_until_true(
                    lambda: cls._safe_action(action_fn),
                    timeout_ms=8000,
                    interval_ms=500,
                    error_message=f"Element '{element_name}' did not stabilize in time",
                )
                print(f"[Recovery Engine] Recovery SUCCESSFUL after waiting out timing issue.")
                return True
            except Exception:
                pass

        elif category == "Locator Ambiguity":
            # Strategy 4: A strict-mode violation means the locator matched multiple elements.
            # `locator_str` is a framework locator-expression (e.g. "get_by_role(...)"), not raw
            # CSS, and RecoveryEngine has no access to BasePage's expression parser — so rather
            # than guess at rebuilding a scoped Locator here, retry the caller's own action_fn a
            # few times. This recovers the common transient case (a duplicate DOM node from an
            # in-flight re-render that resolves itself within a second or two); a persistently
            # ambiguous locator will still correctly fail and fall through to Locator Issue tracking.
            try:
                RetryManager.retry_on_exception(action_fn, retries=2, delay_s=1.0)
                print(f"[Recovery Engine] Recovery SUCCESSFUL after retrying past locator ambiguity.")
                return True
            except Exception:
                pass

        elif category == "Locator Issue":
            # Strategy 5: Track locator failure (ranking will adjust)
            LocatorTracker.track_failure(element_name, locator_str)
            print(f"[Recovery Engine] Strategy: Logged failure for locator '{locator_str}'. Ranking updated.")

        return False

    @staticmethod
    def _safe_action(action_fn) -> bool:
        """Wraps action_fn as a boolean predicate for RetryManager.retry_until_true."""
        action_fn()
        return True

    @staticmethod
    def _remember_popup_selector(selector: str) -> None:
        """Records a working popup-dismiss selector in ExecutionMemory so future healing/AI
        context has a record of which obstruction patterns this target site actually presents
        (changes2.md: "AI memory across executions")."""
        try:
            from core.execution_memory import ExecutionMemory
            # "popups_handled" is seeded as a list (see ExecutionMemory.load_memory's default
            # schema), so update_key's dict-key argument is unused here — it appends `selector`
            # directly to that list.
            ExecutionMemory.update_key("popups_handled", "selector", selector)
        except Exception:
            pass
