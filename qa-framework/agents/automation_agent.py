import json
from pathlib import Path
from agents.base_agent import BaseAgent
from core.config_manager import ConfigManager
from typing import Dict, Any

# Fields a test case carries for bookkeeping/assertions rather than as a Page Object element
# to fill/click — used both to trim the LLM prompt (Gap 10) and to skip them in the generic
# offline fallback's field-application loop (Gap 3).
#
# Includes both the generic lowercase shape AND TestcaseAgent's actual QA-matrix schema
# (agents/testcase_agent.py: "Test steps", "Expected result", "Test Case ID", "Priority", etc.)
# — TestcaseAgent has only ever emitted the latter (confirmed: every field access in that file
# reads these exact capitalized keys), so a fallback template that only knew the lowercase set
# would try, and fail, to find a `fill_Module`/`fill_Test steps`-style method for every single
# bookkeeping field on every case, and would never look inside "Test steps" at all.
_CASE_META_FIELDS = {
    "id", "test_name", "name", "_category", "category",
    "expected_outcome", "expected_url", "expected_error", "expected_error_message",
    "steps", "description", "preconditions", "priority", "severity",
    "Module", "Feature", "Test scenario ID", "Test Scenario", "Pre-requisites/Preconditions",
    "Test Case ID", "Test condition", "Test case description", "Test steps", "Expected result",
    "Test case type", "Priority", "Automation feasibility", "Execution status", "Comments",
    "Impact", "Risk Score", "Risk Tier",
}

# How many representative test cases to embed in the LLM prompt. The generated script always
# parametrizes over the FULL test_data_{feature}.json file at pytest-run time (matching the
# test_script_generation constitution's own documented pattern), so the LLM only needs enough
# examples to learn the field shape/naming, not every case — embedding all of them just inflates
# the prompt without adding information the generated code will actually use. See Gap 10.
_MAX_PROMPT_CASES = 12


class AutomationAgent(BaseAgent):
    """
    Translates structured test cases into executable Pytest/Playwright scripts
    utilizing framework Page Objects and Element Repositories.
    """

    def __init__(self, context=None):
        super().__init__(
            name="Automation Script Generator Agent",
            constitutions=["automation", "reporting", "ai-agent", "test_script_generation"],
            context=context,
        )

    @staticmethod
    def _expected_page_class_info(feature: str):
        """Returns (class_name, module_path) for the feature's real, already-generated main Page
        Object — pages/{feature}_page.py, "to be used in test scripts" per its own docstring
        (see orchestrator.py Stage 11's po_main_class_name, the exact same naming convention
        applied here) — or None if that file doesn't exist yet. pain-point.md Gap 1: the prompt
        previously only showed a generic placeholder example (constitutions/test_script_generation.md's
        `LoginPage`), never the real class/import path for the current feature, so the LLM would
        sometimes generalize by defining its own new Page Object class from scratch instead of
        using the one Stage 11 already generated."""
        page_path = Path(__file__).parent.parent / "pages" / f"{feature}_page.py"
        if not page_path.exists():
            return None
        class_name = "".join(x.capitalize() for x in feature.split("_")) + "Page"
        module_path = f"pages.{feature}_page"
        return class_name, module_path

    @staticmethod
    def _load_known_element_names(feature: str) -> list:
        """Reads element_repository/{feature}.json (same path convention GenerationValidator
        uses at Stage 15) and returns its top-level locator key names, so Script Generation can
        ground itself in what's real instead of Stage 15 being the first place a fabricated
        element name gets caught."""
        repo_path = Path(__file__).parent.parent / "element_repository" / f"{feature}.json"
        if not repo_path.exists():
            return []
        try:
            with open(repo_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return [k for k in data.keys() if not k.startswith("_")]
        except Exception:
            pass
        return []

    def execute(self, test_cases_input: Any) -> Dict[str, Any]:
        """
        Generates Python Playwright code for given test cases.
        """
        site_config = ConfigManager.get_site_config()
        default_feature = site_config.get("default_feature", "feature")
        default_page_path = site_config.get("default_page_path", "/")

        feature = default_feature
        page_path = default_page_path
        test_cases = test_cases_input
        if isinstance(test_cases_input, dict) and "test_cases" in test_cases_input:
            test_cases = test_cases_input["test_cases"]
            feature = test_cases_input.get("feature", default_feature)
            page_path = test_cases_input.get("page_path", default_page_path)

        page_path_clean = page_path.strip("/")

        system_prompt = self.get_system_prompt(
            "Your job is to generate Python Pytest/Playwright test code adhering to the POM and automation guidelines.\n"
            "CRITICAL: Do NOT generate direct backend API calls or API schema validations. Focus strictly on browser automation using Playwright.\n"
            "The scripts MUST load ALL test data dynamically from the external test_data_{feature}.json file at test-run time via "
            "DataLoader and parametrize over it directly — the sample cases below are only to show you the field shape, do not assume "
            "they are the only cases the generated script will run against.\n"
            "CRITICAL: Do NOT generate explicit screenshot calls (e.g., ScreenshotManager). The Page Object Model automatically handles screenshot capturing via the Strategy Engine.\n"
            "CRITICAL: NEVER call `sync_playwright()`, `browser.new_context()`, or `p.chromium.launch()` directly, and never define a custom "
            "fixture that launches its own browser. The framework's BrowserManager already owns the single Playwright driver instance for the "
            "whole test session (see conftest.py). Test functions MUST accept the framework's `page` fixture (and `browser_context` fixture if "
            "you need to persist login state via core.session_manager.SessionManager) exactly like the compliant schema in the "
            "test_script_generation constitution. Starting a second Playwright driver inside a test file conflicts with the one BrowserManager "
            "already started and causes 'Sync API inside asyncio loop' failures."
        )

        # Gap 10: send only a representative sample of cases, not the full list — the generated
        # script parametrizes over the complete test_data_{feature}.json file at pytest-run time
        # regardless, so embedding every case here only inflates the prompt (a real 150-case run
        # measured ~44K estimated tokens and timed out on all 5 retry attempts) without the LLM
        # ever needing that data for anything other than learning the field shape.
        prompt_cases = test_cases[:_MAX_PROMPT_CASES] if isinstance(test_cases, list) else test_cases
        total_case_note = (
            f"\n\n(Showing {len(prompt_cases)} of {len(test_cases)} total test cases as a representative "
            f"sample — the generated script must load and parametrize over ALL cases in "
            f"test_data_{feature}.json at runtime, not just these.)"
            if isinstance(test_cases, list) and len(test_cases) > len(prompt_cases) else ""
        )

        # pain-point.md Gap 1 (follow-up): this prompt previously never told the LLM which
        # element names are real. Test cases (post-fix) only reference real elements in their own
        # steps, but the LLM would still invent plausible-sounding supporting locators (e.g.
        # 'footer_section', 'search_submit_button') for structural completeness — GenerationValidator
        # (Stage 15) caught these, but only after a full script had already been written. Passing
        # the real element names here lets the LLM ground itself instead of guessing.
        known_elements = self._load_known_element_names(feature)
        elements_note = (
            f"\n\nReal elements discovered on this site for feature '{feature}' — every call to "
            f"self.get_element(...)/fill_*/click_*/select_*/perform_action_on_* etc. MUST use a "
            f"name from this exact list; do not invent, guess, or assume any element beyond it:\n"
            f"{', '.join(sorted(known_elements))}"
            if known_elements else ""
        )

        # pain-point.md Gap 1: give the LLM the real Page Object class/import path for this
        # feature, not just the constitution's generic placeholder example — see
        # _expected_page_class_info's docstring for why this was needed.
        page_class_info = self._expected_page_class_info(feature)
        page_class_note = (
            f"\n\nThe Page Object for this feature already exists — you MUST import and use it "
            f"exactly as-is, not redefine it:\n"
            f"    from {page_class_info[1]} import {page_class_info[0]}\n"
            f"Do NOT define a new Page Object class (e.g. `class SomethingPage(BasePage)`) "
            f"anywhere in your output. Only import {page_class_info[0]} above, instantiate it "
            f"once per test function (e.g. `page_obj = {page_class_info[0]}(page)`), and call "
            f"its methods — your output must be pytest `def test_*` function(s), never a Page "
            f"Object class definition."
            if page_class_info else ""
        )

        # Stage 11 (Page Object Generation, orchestrator.py) always generates the feature's Page
        # Object with `def navigate(self) -> None: super().navigate(\"<page_path>\")` — the path
        # is baked in, and the override deliberately drops BasePage.navigate()'s `path` parameter.
        # Calling `page_obj.navigate(\"/something\")` against that override raises `TypeError:
        # navigate() takes 1 positional argument but 2 were given` before any real test logic
        # runs, on every single test in the file.
        navigate_note = (
            "\n\nCall the Page Object's navigate() method with NO arguments: `page_obj.navigate()`. "
            "The generated Page Object's own navigate() override already has this feature's page "
            "path baked in (`def navigate(self): super().navigate(\"<path>\")`) and does not accept "
            "a path parameter — passing one raises TypeError immediately."
        )

        # pain-point.md Gap 2: the LLM would sometimes invent a generic dispatch method that
        # takes the element name as an *argument* (e.g. `click_element('search_button')`) instead
        # of this framework's real convention, where the element name is baked into the method
        # *name* itself (`click_search_button()`). No such generic name-as-argument method exists
        # anywhere in the codebase — confirmed via grep. Spelling out the real shape explicitly,
        # the same way page_class_note now does for the Page Object itself.
        dispatch_note = (
            "\n\nElement actions use per-element method NAMES, never a generic method that takes "
            "the element name as an argument. For an element named 'search_button': call "
            "`page_obj.click_search_button()` — never `page_obj.click_element('search_button')`, "
            "`page_obj.click('search_button')`, `page_obj.perform_action('search_button')`, or any "
            "other form that passes the element name as a function argument. The valid method-name "
            "prefixes are `click_`, `fill_`, `select_`, `check_`, `get_`, and `perform_action_on_` — "
            "each followed directly by the element name with no parentheses in between (e.g. "
            "`fill_search_input(value)`, `perform_action_on_search_button()`)."
        )

        # pain-point.md Gap 2, Phase 2: the constitution previously documented (wrongly) that
        # test_data_{feature}.json is a dict keyed by category — TestcaseAgent has only ever
        # produced a flat list. Phase 1 fixed the constitution text itself; this restates it
        # directly in the prompt too (same belt-and-suspenders pattern as elements_note/
        # page_class_note/dispatch_note above), since a constitution fix alone still relies on the
        # LLM correctly reading and prioritizing it over any residual bias toward a dict shape.
        test_data_schema_note = (
            f"\n\ntest_data_{feature}.json (loaded via DataLoader.load_json) is ALWAYS a flat "
            f"JSON list of test case objects — never a dict keyed by category "
            f"(no 'positive_cases'/'negative_cases'/etc.). Parametrize over it directly, e.g. "
            f"`@pytest.mark.parametrize(\"data\", DataLoader.load_json(\"test_data_{feature}.json\"))`. "
            f"Do NOT call `.get(...)` or index with `[...]` on the loaded value itself — it is "
            f"already the list you need. If a test must target one category specifically, filter "
            f"on each case's own 'Test condition' field (e.g. `[d for d in data if "
            f"d.get('Test condition') == 'Positive']`) instead of assuming pre-split dict keys."
        )

        # pain-point.md Gap 3: the LLM would invent `pytest.assume` (a soft-assertion API from a
        # third-party plugin never installed in this project — confirmed absent from
        # requirements.txt) and crash every single generated test with AttributeError at that
        # exact line, before any of the test's real logic ever ran. Nothing previously told the
        # LLM which assertion mechanism is actually available.
        assertion_note = (
            "\n\nUse plain Python `assert` statements for all verifications. Do NOT use "
            "`pytest.assume`, `pytest_check`, or any other soft-assertion library/context-manager "
            "— none is installed in this project (see requirements.txt: only pytest, "
            "pytest-playwright, pytest-xdist, pytest-rerunfailures, allure-pytest). Using an "
            "uninstalled assertion helper raises AttributeError immediately, before any real test "
            "logic runs."
        )

        # pain-point.md Gap 4: even after the action-execution logic (which element to click/fill)
        # became generic — deriving the target from each case's own 'Test steps' rather than
        # hardcoded IDs — the *assertion/verification* logic was still keyed on hardcoded
        # `Test Scenario`/`Test Case ID` string comparisons, with expected-value variables left at
        # an initialized `""` default for any case outside the hardcoded set. Since an empty
        # string is a substring of everything, `assert "" in page.url` can never fail — the test
        # reports PASSED having verified nothing, which is worse than a loud failure.
        generic_logic_note = (
            "\n\nDo NOT write `if data['Test Scenario'] == '...'`/`if data['Test Case ID'] == "
            "'TC_001'`-style hardcoded branches to decide what to assert. The sample cases shown "
            "above are only a representative subset — a script with per-scenario/per-ID assertion "
            "branches will either crash or, worse, silently verify nothing for every case outside "
            "that subset. Instead, derive the expected outcome from each case's OWN "
            "`data['Expected result']` field at runtime (e.g. extract a URL fragment, page title "
            "substring, or text snippet from that field and assert it appears in the actual page "
            "state), so the identical assertion logic correctly verifies any case regardless of "
            "its specific ID or scenario name. NEVER initialize an expected-value variable to "
            "an empty string/list and then assert `variable in page.url` (or similar) without "
            "first confirming that variable was actually populated for this case — an empty "
            "string is a substring of everything, so that assertion can never fail and silently "
            "verifies nothing; assert something concrete about the case, or explicitly "
            "`pytest.fail(...)` if this case's expected outcome couldn't be determined, rather "
            "than letting an unpopulated variable produce a false pass."
        )

        # pain-point.md Gap 6: the LLM correctly used `page.url` (a real Playwright property, no
        # parens) but then generalized that same no-parens usage to `page.title`, which is
        # actually a METHOD in Playwright's sync API — `page.title()`. Confirmed directly against
        # the installed package (`inspect.isfunction(Page.title)` → True; `Page.url` is a real
        # `@property`). Nothing previously told the LLM these two behave differently.
        playwright_api_note = (
            "\n\nPlaywright API reminder: `page.title` is a METHOD — you must call it as "
            "`page.title()` to get the page's title string. This is different from `page.url`, "
            "which is a property (no parentheses, just `page.url`). Do not assume both work the "
            "same way — calling `page.title` without `()` returns the method object itself, not "
            "a string, and any `.lower()`/string operation on it raises AttributeError."
        )

        # pain-point.md Gap 7: a fresh live execution timed out at exactly 30000ms on
        # `page.wait_for_load_state('networkidle')` called right after `page_obj.navigate()`.
        # Confirmed against Playwright's own installed docstring: 'networkidle' is explicitly
        # marked "DISCOURAGED... Don't use this method for testing" because real-world sites with
        # continuing background network activity (analytics beacons, ads, polling, websockets)
        # may never go fully idle for 500ms, so the wait can hang until timeout regardless of
        # whether the page is actually usable. `BasePage.navigate()`/`.click()`/`.fill()` already
        # wait for their own target state internally (EIL's `validate_navigation()` plus
        # `_execute_with_healing`'s `locator.wait_for(state="visible", ...)`), so no additional
        # manual `wait_for_load_state` call is needed after calling them.
        wait_strategy_note = (
            "\n\nDo NOT call `page.wait_for_load_state('networkidle')` (or "
            "`wait_for_load_state()` with no argument, which defaults to `'load'` but has the "
            "same fragility) anywhere in the generated script. Playwright's own documentation "
            "marks `'networkidle'` as DISCOURAGED for testing: real-world sites with continuous "
            "background network activity (analytics, ads, polling, websockets) may never go "
            "fully idle, so this call can hang for the full default timeout even though the page "
            "is already fully usable. `BasePage.navigate()`, `.click()`, `.fill()`, and every "
            "other page-object action method already wait for the correct state internally before "
            "returning — never add a manual `page.wait_for_load_state(...)` call after them. If a "
            "specific dynamic UI update genuinely needs waiting for, wait for that specific "
            "element/locator's own state instead (e.g. `locator.wait_for(state='visible')`), never "
            "the whole page's network activity."
        )

        # pain-point.md Gap 8 (second half): a fresh regeneration used zero `allure.step(...)`
        # calls at all — nothing previously told the LLM this was expected on every generated
        # script, so it was purely opportunistic. This directly matches the same generation's own
        # Quality Review flag ("NEEDS_REVISION... Logger invocation: the test script does not
        # invoke a logger to mark important milestones, actions, or expectations — violates Part
        # 2, Section 1 of the REVIEW CONSTITUTION"), and without it there's no live console
        # step-by-step narration for that script at all, regardless of the framework's own
        # listener support for it — undermining changes.md's execution-visibility ask.
        narration_note = (
            "\n\nWrap every logically distinct action and verification in the test body in its "
            "own `with allure.step(\"<description>\"):` block, with a short, specific description "
            "naming the concrete action (e.g. `with allure.step(f\"Action: Fill "
            "'{element_name}' with '{value}'\"):`, `with allure.step(\"Verification: Assert "
            "search results contain '{term}'\"):`). This is a REQUIRED milestone-narration rule "
            "(REVIEW CONSTITUTION Part 2, Section 1), not optional styling — every action and "
            "every assertion needs its own step, not one large step wrapping the whole test body. "
            "The framework surfaces these step titles live on the console as each one starts and "
            "whether it passed or failed, so a missing or overly-coarse step directly reduces how "
            "much of the test's real progress a developer can see while it runs."
        )

        prompt = (
            f"Test cases: {prompt_cases}{total_case_note}{elements_note}{page_class_note}"
            f"{navigate_note}{dispatch_note}{test_data_schema_note}{assertion_note}{generic_logic_note}"
            f"{playwright_api_note}{wait_strategy_note}{narration_note}"
        )
        response = self.call_gemini(prompt, system_prompt)

        generated_code = ""
        if response:
            # Extract python code block if present
            if "```python" in response:
                generated_code = response.split("```python")[1].split("```")[0].strip()
            else:
                generated_code = response.strip()

        # Fallback to a generic, Page-Object-driven DDT template if live inference is skipped or
        # fails. Deliberately makes no assumption about the feature's domain (no booking/ticketing
        # step sequences) and never references a raw Playwright locator — every interaction goes
        # through BasePage's dynamic dispatch (fill_*/select_*/check_*/perform_action_on_*),
        # driven purely by whichever element names actually appear in each test case and the real
        # element repository. See Gap 3.
        if not generated_code:
            # Must import the MAIN `{feature}_page.py` class (same one `page_class_info` points
            # the LLM prompt at above), not the raw `{feature}_generated.py` class directly.
            # BasePage._load_locators() derives the element_repository/{feature}.json filename by
            # snake-casing the instantiated class's own name and stripping a trailing "_page" —
            # it has no way to know about the extra "_generated" suffix on the raw generated
            # class, so instantiating that class directly finds no matching repository file at
            # all and every fill_*/click_* call raises KeyError ("not registered in the locator
            # repository") before any real action happens. The main class's name already ends in
            # plain "_page", which strips down to the real repository filename correctly, and it
            # inherits every fill_*/click_*/select_* method from the generated class regardless.
            if page_class_info:
                class_name, module_name = page_class_info[0], page_class_info[1]
            else:
                class_name = "".join(x.capitalize() for x in feature.split("_")) + "GeneratedPage"
                module_name = f"pages.{feature}_generated"

            generated_code = f"""import re
import pytest
from {module_name} import {class_name}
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

raw_test_data = DataLoader.load_json("test_data_{feature}.json")
all_cases = []
if isinstance(raw_test_data, list):
    all_cases = raw_test_data
elif isinstance(raw_test_data, dict):
    for key, value in raw_test_data.items():
        if isinstance(value, list):
            for case in value:
                case["_category"] = key
                all_cases.append(case)

_META_FIELDS = {_CASE_META_FIELDS!r}
_QUOTED_RE = re.compile(r"'([^']*)'|\\"([^\\"]*)\\"|`([^`]*)`")
_KEY_MAP = {{
    "tab": "Tab", "enter": "Enter", "space": "Space", "escape": "Escape",
    "arrowdown": "ArrowDown", "arrowup": "ArrowUp", "arrowleft": "ArrowLeft", "arrowright": "ArrowRight",
}}


def _quoted_values(text):
    \"\"\"Every single/double/backtick-quoted token in a natural-language step or expected-result
    string. TestcaseAgent consistently quotes the real element name and any literal value it
    wants applied (e.g. \\"Click the 'about_link' in the footer.\\", \\"...page title/URL reflects
    'About Us'.\\"), so this is how real element names/values get pulled out of free text without
    any hardcoded business-domain assumptions.\"\"\"
    return [a or b or c for a, b, c in _QUOTED_RE.findall(text or "")]


def _run_step(page, page_obj, step_text, known_elements):
    \"\"\"Interprets one natural-language 'Test steps' entry against the real Page Object --
    generic verb + quoted-token parsing grounded in the site's actual discovered element
    repository, no hardcoded element names or assumed business domain. Returns True if an
    action was actually performed.\"\"\"
    if not isinstance(step_text, str) or not step_text.strip():
        return False
    lower = step_text.lower()

    m = re.search(r"navigate\\s+(?:directly\\s+)?to\\s+.*?['\\"]([/][^'\\"]*)['\\"]", step_text, re.IGNORECASE)
    if m:
        navigate = getattr(page_obj, "navigate", None)
        if callable(navigate):
            navigate(m.group(1))
            return True

    m = re.search(r"click\\s+(?:on\\s+|the\\s+)?[\\"'`]?([a-zA-Z_][a-zA-Z0-9_]*)[\\"'`]?", step_text, re.IGNORECASE)
    if m and m.group(1) in known_elements:
        name = m.group(1)
        action = getattr(page_obj, f"click_{{name}}", None) or getattr(page_obj, f"perform_action_on_{{name}}", None)
        if callable(action):
            action()
            return True

    if ("input" in lower or "type" in lower) and " into " in lower:
        m = re.search(r"\\binto\\s+(?:the\\s+)?[\\"'`]?([a-zA-Z_][a-zA-Z0-9_]*)[\\"'`]?", step_text, re.IGNORECASE)
        if m:
            name = m.group(1)
            method = getattr(page_obj, f"fill_{{name}}", None)
            if callable(method):
                quoted = [q for q in _quoted_values(step_text) if q != name]
                value = quoted[0] if quoted else ""
                method(value)
                return True

    m = re.search(r"select\\s+[\\"'`]([a-zA-Z_][a-zA-Z0-9_]*)[\\"'`]", step_text, re.IGNORECASE)
    if m and m.group(1) in known_elements:
        name = m.group(1)
        action = getattr(page_obj, f"click_{{name}}", None) or getattr(page_obj, f"perform_action_on_{{name}}", None)
        if callable(action):
            action()
            return True

    m = re.search(
        r"press\\s+['\\"]?(tab|enter|space|escape|arrow\\s*down|arrow\\s*up|arrow\\s*left|arrow\\s*right)['\\"]?\\s*key",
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
            action = getattr(page_obj, f"click_{{name}}", None) or getattr(page_obj, f"perform_action_on_{{name}}", None)
            if callable(action):
                action()
                return True

    return False


def _apply_field(page_obj, key, value):
    \"\"\"Legacy fallback for test-data records that use a flat field:value shape (the element
    name as the dict key itself) instead of a 'Test steps' narrative -- tried after the step
    interpreter so both test-data shapes work without either agent needing to guess the
    other's format. Generic dynamic dispatch (BasePage.__getattr__), no hardcoded element
    names or assumed business domain.\"\"\"
    for prefix in ("fill_", "select_", "check_", "perform_action_on_"):
        method = getattr(page_obj, f"{{prefix}}{{key}}", None)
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
    \"\"\"Clicks the first Submit/primary-action element found in the real element repository --
    classification-driven (SEDE's own control classification), not a hardcoded element name.
    Only used as a last resort when nothing in the case's own 'Test steps'/fields already
    triggered an action.\"\"\"
    for name, entry in (getattr(page_obj, "locators", None) or {{}}).items():
        subtype = ((entry or {{}}).get("classification") or {{}}).get("subtype", "")
        if subtype in ("Submit Button", "Button"):
            action = getattr(page_obj, f"click_{{name}}", None) or getattr(page_obj, f"perform_action_on_{{name}}", None)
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
    \"\"\"Data-driven walk of every generated test case. Each case's own 'Test steps' (a list of
    natural-language instructions naming real Page Object elements in quotes) drives the
    interaction; flat field:value records are also supported via `_apply_field`. `page` /
    `browser_context` come from the framework's conftest.py fixtures (BrowserManager-backed,
    function-scoped for isolation) rather than a locally launched browser.
    \"\"\"
    global _logged_in, _browser_crashed
    if _browser_crashed:
        pytest.fail("Skipping test case execution due to prior browser crash/closure.")

    eil = ExecutionIntelligenceLayer(page)
    page_obj = {class_name}(page)
    known_elements = set(getattr(page_obj, "locators", None) or {{}})

    try:
        eil.validate_browser_state()
        # No path argument here: Stage 11's generated Page Object overrides navigate() as
        # navigate(self) -> super().navigate("{page_path_clean}") with the feature's page path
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
            assert expected_url in page.url, f"Expected URL to contain '{{expected_url}}', got '{{page.url}}'"

        expected_error = case.get("expected_error") or case.get("expected_error_message")
        if expected_error:
            assert expected_error in page.content(), f"Expected error message '{{expected_error}}' not found on page"

        expected_result = case.get("Expected result") or case.get("expected_outcome")
        if expected_result:
            # Drop quoted terms that are themselves a real element name (e.g. "...the category
            # associated with 'category_card_link_3'") -- that's TestcaseAgent referencing its own
            # internal repository key as shorthand for "whatever this element leads to", not text
            # that will ever literally appear on the resulting page, so it can't be verified this
            # way and would always produce a false failure.
            candidates = [c for c in _quoted_values(expected_result) if c not in known_elements]
            if candidates:
                haystack = f"{{page.url}} {{page.title()}} {{page.content()}}".lower()
                assert any(c.lower() in haystack for c in candidates), (
                    f"None of the expected outcome's quoted terms {{candidates}} were found in the "
                    f"resulting page state (url={{page.url}})."
                )

    except EILBrowserCrashError as e:
        _browser_crashed = True
        print(f"[EIL Fatal] Browser crashed or closed: {{e}}")
        raise
"""
        return {
            "status": "success",
            "agent": self.name,
            "system_prompt_preview": system_prompt[:300] + "...",
            "output": generated_code,
            # pain-point.md Gap 1: the caller needs the exact prompt/system_prompt pair (not just
            # a truncated preview) to reconstruct LlmExecutionManager's cache key and invalidate
            # it if Stage 15 later proves this generation invalid — see run_stage_15.
            "prompt": prompt,
            "system_prompt": system_prompt,
        }
