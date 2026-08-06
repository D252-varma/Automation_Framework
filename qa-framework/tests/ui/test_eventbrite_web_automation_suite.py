import re
import pytest
from pages.eventbrite_web_automation_suite_page import EventbriteWebAutomationSuitePage
from utilities.data_loader import DataLoader
from core.eil import ExecutionIntelligenceLayer, EILBrowserCrashError
from core.config_manager import ConfigManager
from core.session_manager import SessionManager

# NOTE: This test intentionally does NOT define its own browser-launching fixture. The
# framework's `page` / `browser_context` fixtures (conftest.py) already own the single
# Playwright driver instance (BrowserManager) for the whole session, including tracing,
# video, HAR, and defect evidence capture. Starting a second sync_playwright() here would
# conflict with that instance and fail with "Sync API inside asyncio loop".
_logged_in = False
_browser_crashed = False

raw_test_data = DataLoader.load_json("test_data_eventbrite_web_automation_suite.json")
all_cases = []
if isinstance(raw_test_data, list):
    all_cases = raw_test_data
elif isinstance(raw_test_data, dict):
    for key, value in raw_test_data.items():
        if isinstance(value, list):
            for case in value:
                case["_category"] = key
                all_cases.append(case)

_META_FIELDS = {'Risk Tier', 'Pre-requisites/Preconditions', 'Execution status', 'description', 'Test Case ID', 'expected_error_message', 'Risk Score', 'name', 'Priority', 'test_name', 'category', 'Module', 'Automation feasibility', 'Test case type', 'Test scenario ID', 'preconditions', 'expected_outcome', 'Expected result', '_category', 'priority', 'Test steps', 'Feature', 'severity', 'expected_error', 'Test case description', 'Impact', 'id', 'Test Scenario', 'expected_url', 'steps', 'Test condition', 'Comments'}
_QUOTED_RE = re.compile(r"'([^']*)'|\"([^\"]*)\"|`([^`]*)`")
_KEY_MAP = {
    "tab": "Tab", "enter": "Enter", "space": "Space", "escape": "Escape",
    "arrowdown": "ArrowDown", "arrowup": "ArrowUp", "arrowleft": "ArrowLeft", "arrowright": "ArrowRight",
}


def _quoted_values(text):
    """Every single/double/backtick-quoted token in a natural-language step or expected-result
    string. TestcaseAgent consistently quotes the real element name and any literal value it
    wants applied (e.g. \"Click the 'about_link' in the footer.\", \"...page title/URL reflects
    'About Us'.\"), so this is how real element names/values get pulled out of free text without
    any hardcoded business-domain assumptions."""
    return [a or b or c for a, b, c in _QUOTED_RE.findall(text or "")]


def _run_step(page, page_obj, step_text, known_elements):
    """Interprets one natural-language 'Test steps' entry against the real Page Object --
    generic verb + quoted-token parsing grounded in the site's actual discovered element
    repository, no hardcoded element names or assumed business domain. Returns True if an
    action was actually performed."""
    if not isinstance(step_text, str) or not step_text.strip():
        return False
    lower = step_text.lower()

    m = re.search(r"navigate\s+(?:directly\s+)?to\s+.*?['\"]([/][^'\"]*)['\"]", step_text, re.IGNORECASE)
    if m:
        navigate = getattr(page_obj, "navigate", None)
        if callable(navigate):
            navigate(m.group(1))
            return True

    m = re.search(r"click\s+(?:on\s+|the\s+)?[\"'`]?([a-zA-Z_][a-zA-Z0-9_]*)[\"'`]?", step_text, re.IGNORECASE)
    if m and m.group(1) in known_elements:
        name = m.group(1)
        action = getattr(page_obj, f"click_{name}", None) or getattr(page_obj, f"perform_action_on_{name}", None)
        if callable(action):
            action()
            return True

    if ("input" in lower or "type" in lower) and " into " in lower:
        m = re.search(r"\binto\s+(?:the\s+)?[\"'`]?([a-zA-Z_][a-zA-Z0-9_]*)[\"'`]?", step_text, re.IGNORECASE)
        if m:
            name = m.group(1)
            method = getattr(page_obj, f"fill_{name}", None)
            if callable(method):
                quoted = [q for q in _quoted_values(step_text) if q != name]
                value = quoted[0] if quoted else ""
                method(value)
                return True

    m = re.search(r"select\s+[\"'`]([a-zA-Z_][a-zA-Z0-9_]*)[\"'`]", step_text, re.IGNORECASE)
    if m and m.group(1) in known_elements:
        name = m.group(1)
        action = getattr(page_obj, f"click_{name}", None) or getattr(page_obj, f"perform_action_on_{name}", None)
        if callable(action):
            action()
            return True

    m = re.search(
        r"press\s+['\"]?(tab|enter|space|escape|arrow\s*down|arrow\s*up|arrow\s*left|arrow\s*right)['\"]?\s*key",
        step_text, re.IGNORECASE,
    )
    if m:
        page.keyboard.press(_KEY_MAP[m.group(1).lower().replace(" ", "")])
        return True

    if "browser back" in lower or "back button" in lower:
        page.go_back()
        return True

    if "press enter" in lower or "initiate search" in lower or "submit the search" in lower or "submit the combined search" in lower:
        page.keyboard.press("Enter")
        return True

    # Last resort: any quoted token in the step that happens to name a real element -- covers
    # verbs (Verify/Observe/Attempt/Use/...) too varied to enumerate individually.
    for name in _quoted_values(step_text):
        if name in known_elements:
            action = getattr(page_obj, f"click_{name}", None) or getattr(page_obj, f"perform_action_on_{name}", None)
            if callable(action):
                action()
                return True

    return False


def _apply_field(page_obj, key, value):
    """Legacy fallback for test-data records that use a flat field:value shape (the element
    name as the dict key itself) instead of a 'Test steps' narrative -- tried after the step
    interpreter so both test-data shapes work without either agent needing to guess the
    other's format. Generic dynamic dispatch (BasePage.__getattr__), no hardcoded element
    names or assumed business domain."""
    for prefix in ("fill_", "select_", "check_", "perform_action_on_"):
        method = getattr(page_obj, f"{prefix}{key}", None)
        if not callable(method):
            continue
        try:
            method(value)
            return True
        except TypeError:
            try:
                method()
                return True
            except Exception:
                continue
        except Exception:
            continue
    return False


def _submit(page_obj):
    """Clicks the first Submit/primary-action element found in the real element repository --
    classification-driven (SEDE's own control classification), not a hardcoded element name.
    Only used as a last resort when nothing in the case's own 'Test steps'/fields already
    triggered an action."""
    for name, entry in (getattr(page_obj, "locators", None) or {}).items():
        subtype = ((entry or {}).get("classification") or {}).get("subtype", "")
        if subtype in ("Submit Button", "Button"):
            action = getattr(page_obj, f"click_{name}", None) or getattr(page_obj, f"perform_action_on_{name}", None)
            if callable(action):
                try:
                    action()
                    return True
                except Exception:
                    continue
    return False


@pytest.mark.ui
@pytest.mark.parametrize(
    "case", all_cases,
    ids=lambda c: c.get("Test Case ID") or c.get("id") or c.get("test_name") or "test_case",
)
def test_automated_flows(page, browser_context, case):
    """Data-driven walk of every generated test case. Each case's own 'Test steps' (a list of
    natural-language instructions naming real Page Object elements in quotes) drives the
    interaction; flat field:value records are also supported via `_apply_field`. `page` /
    `browser_context` come from the framework's conftest.py fixtures (BrowserManager-backed,
    function-scoped for isolation) rather than a locally launched browser.
    """
    global _logged_in, _browser_crashed
    if _browser_crashed:
        pytest.fail("Skipping test case execution due to prior browser crash/closure.")

    eil = ExecutionIntelligenceLayer(page)
    page_obj = EventbriteWebAutomationSuitePage(page)
    known_elements = set(getattr(page_obj, "locators", None) or {})

    try:
        eil.validate_browser_state()
        # No path argument here: Stage 11's generated Page Object overrides navigate() as
        # navigate(self) -> super().navigate("") with the feature's page path
        # already baked in -- passing a path here would raise TypeError (too many arguments).
        page_obj.navigate()

        # Generic auth detection: if a standard login form is present (the framework's own
        # element-capture convention for auth locators, not a site-specific assumption), sign in
        # once using the active site's credentials before applying this case's own fields.
        if "auth_login_email_input" in page_obj.locators and not _logged_in:
            email = ConfigManager.get_site_credential("primary_email", "dummy_user@example.com")
            password = ConfigManager.get_site_credential("primary_password", "DummyPassword123")
            if page_obj.is_visible("auth_login_email_input"):
                page_obj.fill_auth_login_email_input(email)
                if "auth_login_password_input" in page_obj.locators:
                    page_obj.fill_auth_login_password_input(password)
                if "auth_login_submit_button" in page_obj.locators:
                    page_obj.click_auth_login_submit_button()
                    page.wait_for_load_state("domcontentloaded")
                SessionManager.save_state(browser_context, "default")
                _logged_in = True

        steps = case.get("Test steps", case.get("steps", []))
        if isinstance(steps, str):
            steps = [steps]
        did_something = False
        for step_text in steps:
            if _run_step(page, page_obj, step_text, known_elements):
                did_something = True

        for key, value in case.items():
            if key in _META_FIELDS or value is None:
                continue
            if _apply_field(page_obj, key, value):
                did_something = True

        if not did_something:
            _submit(page_obj)
        page.wait_for_timeout(500)

        expected_url = case.get("expected_url")
        if expected_url:
            assert expected_url in page.url, f"Expected URL to contain '{expected_url}', got '{page.url}'"

        expected_error = case.get("expected_error") or case.get("expected_error_message")
        if expected_error:
            assert expected_error in page.content(), f"Expected error message '{expected_error}' not found on page"

        expected_result = case.get("Expected result") or case.get("expected_outcome")
        if expected_result:
            # Drop quoted terms that are themselves a real element name (e.g. "...the category
            # associated with 'category_card_link_3'") -- that's TestcaseAgent referencing its own
            # internal repository key as shorthand for "whatever this element leads to", not text
            # that will ever literally appear on the resulting page, so it can't be verified this
            # way and would always produce a false failure.
            candidates = [c for c in _quoted_values(expected_result) if c not in known_elements]
            if candidates:
                haystack = f"{page.url} {page.title()} {page.content()}".lower()
                assert any(c.lower() in haystack for c in candidates), (
                    f"None of the expected outcome's quoted terms {candidates} were found in the "
                    f"resulting page state (url={page.url})."
                )

    except EILBrowserCrashError as e:
        _browser_crashed = True
        print(f"[EIL Fatal] Browser crashed or closed: {e}")
        raise
