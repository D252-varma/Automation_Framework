import re
from playwright.sync_api import Page

class DefectClassifier:
    @staticmethod
    def classify(error: Exception, locator_name: str, locator_str: str, page: Page) -> dict:
        """
        Classifies a Playwright/Python test exception into actionable categories.
        """
        err_msg = str(error)
        err_type = type(error).__name__
        
        category = "Unknown"
        confidence = 0.5
        cause = "An unhandled exception occurred."
        fix = "Check the traceback and network logs in the execution replay bundle."

        # Case 1: Business Constraint
        if "BusinessConstraintException" in err_type or "Business Constraint" in err_msg:
            return {
                "category": "Business Gate",
                "confidence": 1.0,
                "cause": "The test execution hit a known production business block (e.g. OTP gate).",
                "fix": "No fix needed. This is an expected business constraint on production."
            }

        # Case 2: Stage / Flow Mismatch
        if "AssertionError" in err_type and "[Flow Validator]" in err_msg:
            return {
                "category": "Flow Deviation",
                "confidence": 0.95,
                "cause": "The page navigation sequence deviated from the expected Business Flow Graph.",
                "fix": "Investigate if the site layout changed, or if a dynamic redirect occurred."
            }

        # Case 3: Timeout Error (most common in UI automation)
        if "TimeoutError" in err_type or "timeout" in err_msg.lower():
            # Check 3a: Network issues (404/500/Offline)
            title = page.title().lower()
            current_url = page.url.lower()
            if "404" in title or "not found" in title or "404" in current_url:
                return {
                    "category": "Network / Server Error",
                    "confidence": 0.9,
                    "cause": f"Landed on a 404 page (Title: '{page.title()}', URL: '{page.url}').",
                    "fix": "Verify endpoint routes, server health, or check if the target resource was deleted."
                }

            # Check 3b: Server Error Page (500, Sorry for bug-ging)
            body_text = (page.locator("body").text_content() or "").lower()
            if "sorry for bug-ging" in body_text or "kindly refresh the page" in body_text or "internal server error" in body_text:
                return {
                    "category": "Network / Server Error",
                    "confidence": 0.95,
                    "cause": f"Landed on a 500 or Server Error page (Title: '{page.title()}', URL: '{page.url}').",
                    "fix": "Perform a page reload or check server status/logs."
                }

            # Check 3c: Popup Obstruction
            if "error" in body_text or "something went wrong" in body_text or "session expired" in body_text:
                return {
                    "category": "Popup / Error Dialog Obstruction",
                    "confidence": 0.8,
                    "cause": "An unexpected error toast, alert dialog, or session expiration modal obstructed the element.",
                    "fix": "Add a dynamic recovery profile or rule to handle and dismiss this specific error modal."
                }

            # Check 3c: Timing Issue — the element eventually rendered (it's in the DOM now),
            # it just took longer than the wait allowed. That's a slow page/component, not a
            # broken locator, so it deserves its own category and a different fix.
            if locator_str and not any(m in locator_str for m in ["get_by_", "frame_locator"]):
                try:
                    if page.locator(locator_str).count() > 0:
                        return {
                            "category": "Timing Issue",
                            "confidence": 0.8,
                            "cause": f"The locator '{locator_str}' targeting '{locator_name}' timed out, but the element is present in the DOM now — likely a slow-loading page/component rather than a broken locator.",
                            "fix": "Increase the wait timeout for this element, or wait on a more specific readiness signal (e.g. network idle, a loading spinner disappearing) before interacting."
                        }
                except Exception:
                    pass

            # Check 3d: Selector Issue / Dynamic classes
            if locator_str:
                if any(c in locator_str for c in [".", "#", "class", "id"]):
                    return {
                        "category": "Locator Issue",
                        "confidence": 0.85,
                        "cause": f"The locator '{locator_str}' targeting '{locator_name}' timed out. This often happens with dynamic CSS class names or randomized attributes in CSS-in-JS frameworks.",
                        "fix": "Use data-testid, aria-role, or exact text match/XPath relative anchors instead of CSS class selectors."
                    }
                else:
                    return {
                        "category": "Locator Issue",
                        "confidence": 0.75,
                        "cause": f"The locator '{locator_str}' targeting '{locator_name}' was not found in the DOM within the timeout period.",
                        "fix": "Verify element presence manually using the Playwright trace viewer, or add custom wait times."
                    }

        # Case 4: Strict Mode violation
        if "strict mode violation" in err_msg.lower():
            return {
                "category": "Locator Ambiguity",
                "confidence": 0.95,
                "cause": f"The locator '{locator_str}' resolved to multiple matching elements in the DOM, violating Playwright's strict mode constraint.",
                "fix": "Scope the selector using unique parent tags, or chain it with '>> nth=0' / ':visible'."
            }

        # Case 5: Unexpected Behaviour — nothing above matched, but the page produced genuine
        # uncaught JS errors during this test (captured live by conftest.py's page fixture
        # listeners), so this is more specific than a bare "Unknown".
        try:
            js_errors = getattr(page.context, "js_errors", [])
        except Exception:
            js_errors = []
        if js_errors:
            return {
                "category": "Unexpected Behaviour",
                "confidence": 0.6,
                "cause": f"No specific failure pattern matched, but {len(js_errors)} uncaught JavaScript error(s) were captured on the page during this test (see the evidence bundle's js_errors).",
                "fix": "Review the captured JS errors — this often indicates an application-side bug rather than a test/locator problem."
            }

        return {
            "category": category,
            "confidence": confidence,
            "cause": cause,
            "fix": fix
        }
