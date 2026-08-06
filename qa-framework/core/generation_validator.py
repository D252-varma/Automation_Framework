import ast
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Set

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("generation_validator")


class GenerationValidator:
    """Generation validation before execution (changes2.md "Missing Enterprise Features").

    The existing "Script Review & Quality Audit" stage already checks that a generated script
    parses and that its imported Page Object classes exist — but it never checks whether the
    *element names* the script references (`get_element("X")`, dynamic `click_X()` /
    `perform_action_on_X()` calls) actually exist in that feature's element_repository. A typo'd
    or hallucinated element name currently only surfaces as a KeyError/AttributeError once the
    browser is already running, mid-test — exactly the kind of thing this framework's own
    architecture says should be caught before execution starts.

    This is a static, offline check: no browser, no LLM call.
    """

    # BasePage methods that take an element_name as their first argument (see pages/base_page.py)
    # and are NOT safe for an unregistered name — each of these calls `_execute_with_healing`/
    # raises `KeyError` directly for a name that isn't in the repository. `is_visible` is
    # deliberately excluded: pain-point.md Gap 9 — `BasePage.is_visible()` (`pages/base_page.py`)
    # wraps its own lookup in `try: ... except KeyError: return False`, so it is safe to call with
    # ANY string by its own documented contract, including a name that was never captured — it's
    # the framework's own sanctioned way to probe "does this optional element exist on this page,"
    # not a mistake to flag.
    _ELEMENT_NAME_METHODS = {"get_element", "click", "fill", "get_text", "wait_for_element"}

    @classmethod
    def _referenced_element_names(cls, tree: ast.AST) -> Set[str]:
        """String-literal element names passed to BasePage's element-accessor methods."""
        names: Set[str] = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Attribute) and func.attr in cls._ELEMENT_NAME_METHODS):
                continue
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                names.add(node.args[0].value)
        return names

    @staticmethod
    def _module_resolves(module_name: str) -> bool:
        import importlib.util
        try:
            return importlib.util.find_spec(module_name) is not None
        except (ImportError, ModuleNotFoundError, ValueError):
            return False

    @classmethod
    def _unresolvable_imports(cls, tree: ast.AST, root_dir: Path) -> List[str]:
        """Checks every top-level import in the generated script actually resolves to a real
        module (stdlib, an installed package, or a real first-party module under root_dir) —
        catches a hallucinated import path (e.g. `from utilities.logger import LoggerManager`
        when the real module is `core.logger_manager`) that would otherwise only surface as a
        ModuleNotFoundError at pytest *collection* time, aborting the entire test session rather
        than just this one test."""
        import sys

        unresolvable: List[str] = []
        root_str = str(root_dir)
        path_added = root_str not in sys.path
        if path_added:
            sys.path.insert(0, root_str)
        try:
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if not cls._module_resolves(alias.name):
                            unresolvable.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.level and node.level > 0:
                        continue  # relative import — not applicable to generated flat test files
                    if node.module and not cls._module_resolves(node.module):
                        unresolvable.append(node.module)
        finally:
            if path_added:
                sys.path.remove(root_str)
        return unresolvable

    @staticmethod
    def _hallucinated_pytest_attributes(tree: ast.AST) -> List[str]:
        """pain-point.md Gap 3: detects any `pytest.<attr>` access where <attr> doesn't actually
        exist on the real, installed `pytest` module in this project's venv — catches a
        hallucinated API (the live incident: `with pytest.assume:`, a soft-assertion construct
        from a plugin never installed here) generically, via `hasattr` against the real module,
        rather than hardcoding a denylist of specific bad names (which would only ever catch
        mistakes already seen once). Only checks direct `pytest.X` access — `pytest.mark.ui`/
        `pytest.mark.parametrize`/custom markers are `(pytest.mark).X`, a *different* AST node
        (its `.value` is the `pytest.mark` Attribute node, not a bare `Name('pytest')`), so this
        never walks into `pytest.mark.*` at all and can't false-positive on custom markers."""
        import pytest as _pytest_module

        bad: Set[str] = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == "pytest"
                and not hasattr(_pytest_module, node.attr)
            ):
                bad.add(node.attr)
        return sorted(bad)

    @staticmethod
    def _bare_page_title_usage(tree: ast.AST) -> List[str]:
        """pain-point.md Gap 6: `page.title` is a Playwright METHOD (`page.title()`), not a
        property like `page.url` — a bare `page.title` (no call) evaluates to the method object
        itself, guaranteed to raise AttributeError the moment anything treats it as a string
        (the live incident: `page.title.lower()`). Heuristic: flags any `<name>.title` access
        where <name> is called 'page' or ends in '_page' (this framework's own Playwright Page
        object naming convention — see conftest.py's `page` fixture and BasePage subclasses)
        that is NOT the func of a Call node, i.e. used bare rather than as `page.title()`."""
        called_attr_ids = {
            id(node.func)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        }

        findings: List[str] = []
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Attribute) and node.attr == "title"):
                continue
            base = node.value
            base_name = base.id if isinstance(base, ast.Name) else (
                base.attr if isinstance(base, ast.Attribute) else None
            )
            if not base_name or not (base_name == "page" or base_name.endswith("_page")):
                continue
            if id(node) in called_attr_ids:
                continue  # correctly called as page.title()
            findings.append(
                f"Uses `{base_name}.title` without calling it — Playwright's `page.title` is a "
                f"method, not a property (unlike `page.url`). This will raise AttributeError as "
                f"soon as anything treats the result as a string (e.g. `.lower()`). Call it as "
                f"`{base_name}.title()`."
            )
        return findings

    @staticmethod
    def _discouraged_networkidle_wait(tree: ast.AST) -> List[str]:
        """pain-point.md Gap 7: `page.wait_for_load_state('networkidle')` is explicitly marked
        DISCOURAGED in Playwright's own docstring ("Don't use this method for testing") because
        real-world sites with continuous background network activity (analytics, ads, polling,
        websockets) may never go fully idle for 500ms — the live incident: this call timed out at
        exactly the configured 30000ms default on the very first real page. Generic AST match on
        any `.wait_for_load_state(...)` call whose first positional or `state=` keyword argument
        is the string literal `'networkidle'` — not tied to any variable name, so it catches
        `page.wait_for_load_state(...)`, `new_page.wait_for_load_state(...)`, etc. equally."""
        findings: List[str] = []
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "wait_for_load_state"
            ):
                continue
            state_arg = None
            if node.args and isinstance(node.args[0], ast.Constant):
                state_arg = node.args[0].value
            for kw in node.keywords:
                if kw.arg == "state" and isinstance(kw.value, ast.Constant):
                    state_arg = kw.value.value
            if state_arg == "networkidle":
                base = node.func.value
                base_name = base.id if isinstance(base, ast.Name) else (
                    base.attr if isinstance(base, ast.Attribute) else "page"
                )
                findings.append(
                    f"Calls `{base_name}.wait_for_load_state('networkidle')` — Playwright's own "
                    f"documentation marks 'networkidle' as DISCOURAGED for testing, since sites "
                    f"with continuous background network activity may never go fully idle, "
                    f"causing this to hang until timeout even though the page is already usable. "
                    f"Remove it — page-object action methods already wait for their own correct "
                    f"state internally."
                )
        return findings

    @staticmethod
    def _vacuous_membership_assertions(tree: ast.AST) -> List[str]:
        """pain-point.md Gap 4: detects `assert <name> in <expr>` (or `not in`) where <name> was
        assigned an empty string/list literal somewhere earlier in the same function — the live
        incident: `expected_url_segment = ""` left unset for any case outside a hardcoded ID
        table, then `assert expected_url_segment in page.url.lower()`, which can NEVER fail (an
        empty string is a substring of everything), so the test reports PASSED having verified
        nothing. A generic AST-shape match, not tied to any specific variable name. Deliberately a
        lower-confidence heuristic (no control-flow analysis — doesn't prove the variable is
        *still* empty at the point of the assert, just that it could be), so this is a warning,
        not a hard error, matching the severity conventions already used elsewhere in this file."""
        findings: List[str] = []
        for func_node in ast.walk(tree):
            if not isinstance(func_node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue

            empty_defaulted: Set[str] = set()
            for node in ast.walk(func_node):
                if not isinstance(node, ast.Assign):
                    continue
                is_empty_literal = (
                    (isinstance(node.value, ast.Constant) and node.value.value == "")
                    or (isinstance(node.value, ast.List) and not node.value.elts)
                )
                if is_empty_literal:
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            empty_defaulted.add(target.id)

            if not empty_defaulted:
                continue

            for node in ast.walk(func_node):
                if not isinstance(node, ast.Assert):
                    continue
                test = node.test
                if (
                    isinstance(test, ast.Compare)
                    and isinstance(test.left, ast.Name)
                    and test.left.id in empty_defaulted
                    and any(isinstance(op, (ast.In, ast.NotIn)) for op in test.ops)
                ):
                    findings.append(
                        f"`assert {test.left.id} in ...` (or 'not in'), but '{test.left.id}' was "
                        f"assigned an empty string/list literal earlier in "
                        f"'{func_node.name}' — an empty string is a substring of everything, so "
                        f"this assertion can never fail; if '{test.left.id}' was never actually "
                        f"populated for a given case, this silently verifies nothing instead of "
                        f"failing."
                    )
        return findings

    @staticmethod
    def _has_test_function(tree: ast.AST) -> bool:
        """At least one module-level `def test_*` function — the thing pytest actually collects
        and runs. A generated 'test script' with zero of these (e.g. a misplaced Page Object
        class, seen live in pain-point.md's Gap 1) contributes nothing even when it imports fine."""
        return any(
            isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
            for node in getattr(tree, "body", [])
        )

    # Prefixes whose trailing element name is checked against the real element repository —
    # Page Object Generation (orchestrator.py Stage 11) emits click_/fill_/select_/check_<name>
    # methods matching each element's real control type (POM-001, pain-point-resolved-doc.md).
    # perform_action_on_* is handled separately in validate() below (always flagged, per Stage
    # 11's own convention of never emitting an explicit wrapper for it).
    _CHECKED_DYNAMIC_PREFIXES = ("click_", "fill_", "select_", "check_")

    @classmethod
    def _referenced_dynamic_methods(cls, source: str) -> Set[str]:
        """Dynamic per-element methods like `click_<name>()`, `fill_<name>(...)`, or
        `perform_action_on_<name>()`. pain-point.md Gap 2: previously only scanned for
        click_/perform_action_on_, so an invented `fill_element(...)`/`select_element(...)`/
        `check_element(...)` call (name passed as an argument instead of embedded in the method
        name — a real, observed LLM mistake) would have gone completely unscanned rather than
        just not-yet-hit; now all four checked prefixes are covered uniformly."""
        prefix_pattern = "|".join(re.escape(p) for p in cls._CHECKED_DYNAMIC_PREFIXES)
        return set(re.findall(
            rf"\.(perform_action_on_[a-zA-Z0-9_]+|(?:{prefix_pattern})[a-zA-Z0-9_]+)\s*\(", source
        ))

    @staticmethod
    def _locator_guarded_element_names(source: str) -> Set[str]:
        """pain-point.md Gap 9: an element name that the script itself checks for membership in
        `<page_obj>.locators` before using — `if "name" in page_obj.locators:` — is a real,
        established framework idiom (used identically in `core/auth_strategy_engine.py` and
        `AutomationAgent`'s own offline fallback template) for handling an OPTIONAL element that
        may or may not have been captured for a given site: the guard means any `click_name()`/
        `fill_name(...)`/`get_element("name")` reference nested under it can never actually raise
        KeyError/AttributeError, since it's only reachable when the element genuinely exists. Live
        incident: the offline fallback template's generic auth-detection block
        (`if "auth_login_email_input" in page_obj.locators and not _logged_in: ...`) was flagged as
        an unconditional invalid reference despite being fully guarded and therefore safe to run
        as-is against a site whose repository never captured a login form. A coarse,
        function-body-wide match (not full control-flow analysis, consistent with this class's
        other heuristic checks) — if the literal name appears anywhere as the left operand of an
        `in <expr>.locators` membership test, every reference to that same name anywhere in the
        script is treated as guarded. Errs toward under-flagging (trusting the author's own guard)
        rather than over-blocking legitimately defensive code."""
        return set(re.findall(
            r"""["']([a-zA-Z0-9_]+)["']\s+in\s+[a-zA-Z_][a-zA-Z0-9_.]*\.locators\b""", source
        ))

    @classmethod
    def _test_data_schema_violations(cls, tree: ast.AST) -> List[str]:
        """pain-point.md Gap 2, Phase 3: statically detects `.get(...)` or a string-key subscript
        performed directly on a variable assigned from `DataLoader.load_json(...)` — the exact
        live failure (`AttributeError: 'list' object has no attribute 'get'`) that took down
        pytest collection entirely. The canonical schema for test_data_{feature}.json is always a
        flat list (constitutions/testcase_generation.md, corrected in Phase 1), so `.get(...)` on
        it is *always* wrong regardless of feature/site (lists have no `.get` method at all), and
        a string-key subscript (`data["something"]`) is also always wrong (a list only supports
        integer/slice indexing) — neither check is tied to any specific key name, so this covers
        any future site's generated script the same way, not just this one."""
        load_json_vars: Set[str] = set()
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)):
                continue
            call = node.value
            is_load_json = (
                isinstance(call.func, ast.Attribute)
                and call.func.attr == "load_json"
                and isinstance(call.func.value, ast.Name)
                and call.func.value.id == "DataLoader"
            )
            if is_load_json:
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        load_json_vars.add(target.id)

        if not load_json_vars:
            return []

        violations: List[str] = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in load_json_vars
            ):
                violations.append(
                    f"Calls `.get(...)` directly on '{node.func.value.id}', which was assigned "
                    f"from DataLoader.load_json(...) — test_data_{{feature}}.json is always a "
                    f"flat list (see constitutions/testcase_generation.md), so this will raise "
                    f"AttributeError: 'list' object has no attribute 'get' at pytest collection "
                    f"time, aborting the entire test session, not just this file."
                )
            elif (
                isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name)
                and node.value.id in load_json_vars
            ):
                key_node = node.slice
                if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                    violations.append(
                        f"Indexes '{node.value.id}[\"{key_node.value}\"]', but '{node.value.id}' "
                        f"was assigned from DataLoader.load_json(...) — test_data_{{feature}}.json "
                        f"is always a flat list, so string-key indexing will raise a TypeError at "
                        f"pytest collection time, aborting the entire test session, not just this "
                        f"file."
                    )
        return violations

    @classmethod
    def validate(cls, script_source: str, feature: str, root_dir: Path = None) -> Dict[str, Any]:
        """Returns {"valid": bool, "errors": [...], "warnings": [...]}. `errors` are things that
        will deterministically crash the script at runtime; `warnings` are lower-confidence
        signals (e.g. a page-object module that couldn't be located to cross-check method names)."""
        root_dir = root_dir or Path(__file__).parent.parent
        errors: List[str] = []
        warnings: List[str] = []

        try:
            tree = ast.parse(script_source)
        except SyntaxError as e:
            return {"valid": False, "errors": [f"Script does not parse: {e}"], "warnings": []}

        repo_path = root_dir / "element_repository" / f"{feature}.json"
        if not repo_path.exists():
            warnings.append(f"No element_repository/{feature}.json found — cannot cross-check element names.")
            element_keys: Set[str] = set()
        else:
            try:
                element_keys = set(json.loads(repo_path.read_text(encoding="utf-8")).keys())
            except Exception as e:
                warnings.append(f"Failed to parse element_repository/{feature}.json: {e}")
                element_keys = set()

        # pain-point.md Gap 9: element names the script itself guards with
        # `if "name" in page_obj.locators:` before using — a real, established framework idiom
        # (core/auth_strategy_engine.py; AutomationAgent's offline fallback template) for
        # optional elements. Any reference to a guarded name is unreachable unless the element
        # genuinely exists, so it's excluded from checks 1 and 2 below.
        guarded_names = cls._locator_guarded_element_names(script_source)

        # 1. get_element("X") / click("X") / fill("X", ...) etc. against real repository keys.
        if element_keys:
            for name in sorted(cls._referenced_element_names(tree)):
                if name not in element_keys and name not in guarded_names:
                    errors.append(
                        f"References element '{name}' via get_element()/click()/fill() etc., but "
                        f"'{name}' is not a key in element_repository/{feature}.json — this will raise "
                        f"KeyError at runtime."
                    )

        # 2. Dynamic per-element methods: click_/fill_/select_/check_<name> are all real,
        # generated-per-control-type methods (Stage 11) — their trailing name is checked against
        # the real repository, catching both a genuinely missing element AND the Gap-2 mistake of
        # passing the element name as an argument instead of embedding it in the method name
        # (e.g. `click_element('search_button')` parses as method `click_element`, trailing name
        # `element`, which is never a real repository key). Any other dynamic-method prefix
        # (e.g. `perform_action_on_*`) is a call to a method that was never defined at all.
        for method_call in sorted(cls._referenced_dynamic_methods(script_source)):
            matched_prefix = next(
                (p for p in cls._CHECKED_DYNAMIC_PREFIXES if method_call.startswith(p)), None
            )
            if matched_prefix:
                element_name = method_call[len(matched_prefix):]
                if element_keys and element_name not in element_keys and element_name not in guarded_names:
                    errors.append(
                        f"Calls `{method_call}()`, but no page object method or repository entry for "
                        f"'{element_name}' exists — this will raise AttributeError at runtime."
                    )
            else:
                errors.append(
                    f"Calls `{method_call}()`, but Page Object Generation only ever emits "
                    f"click_/fill_/select_/check_<element_name>() methods — no such method exists "
                    f"on any generated page object. This will raise AttributeError at runtime."
                )

        # 3. Import resolution — a hallucinated import path (pain-point.md Gap 1, e.g.
        # `utilities.logger` when the real module is `core.logger_manager`) only surfaces as a
        # pytest collection-time ModuleNotFoundError, which aborts the ENTIRE test session, not
        # just this file — treated as a hard error like the checks above, not a warning.
        for module_name in sorted(set(cls._unresolvable_imports(tree, root_dir))):
            errors.append(
                f"Imports '{module_name}', which does not resolve to any installed or "
                f"first-party module under {root_dir} — this will raise ModuleNotFoundError at "
                f"pytest collection time, aborting the entire test session, not just this file."
            )

        # 4. At least one real pytest test function. Unlike #3, a file with valid imports but no
        # `def test_*` doesn't crash anything — pytest just collects and runs nothing from it —
        # so this is a warning (a likely-misplaced Page Object or helper module), not a hard error.
        if not cls._has_test_function(tree):
            warnings.append(
                "Generated file defines no `def test_*` function at module level — pytest will "
                "collect it but run nothing from it. This looks like a misplaced Page Object or "
                "helper module rather than an actual test script."
            )

        # 5. Test data schema mismatch (pain-point.md Gap 2, Phase 3): `.get(...)`/string-key
        # indexing directly on DataLoader.load_json(...)'s result assumes a dict, but the
        # canonical schema is always a flat list — module-level code like this runs immediately
        # at pytest COLLECTION time (import), so this crashes the whole test session the same way
        # GAP-003's import-resolution check does, not just one test.
        errors.extend(cls._test_data_schema_violations(tree))

        # 6. Hallucinated pytest attribute (pain-point.md Gap 3, e.g. `pytest.assume` — a
        # soft-assertion plugin never installed in this project). A hard error: this is checked
        # against the real, installed pytest module, so a positive match is a guaranteed
        # AttributeError at test-run time, not a heuristic guess.
        for attr in cls._hallucinated_pytest_attributes(tree):
            errors.append(
                f"References `pytest.{attr}`, which does not exist on the installed pytest "
                f"module in this project (checked via hasattr against the real module) — this "
                f"will raise AttributeError: module 'pytest' has no attribute '{attr}' as soon "
                f"as any test using it runs."
            )

        # 7. Vacuous membership assertion (pain-point.md Gap 4): `assert <name> in ...` where
        # <name> could still hold its empty-string/list default — can never fail, so it silently
        # verifies nothing instead of failing loudly. Heuristic (no control-flow analysis), so a
        # warning rather than a hard error.
        warnings.extend(cls._vacuous_membership_assertions(tree))

        # 8. Bare `page.title` usage (pain-point.md Gap 6): a guaranteed AttributeError the
        # moment the result is treated as a string — checked structurally (is this Attribute node
        # ever the func of a Call), not a guess, so a hard error like the pytest-attribute check.
        errors.extend(cls._bare_page_title_usage(tree))

        # 9. Discouraged `wait_for_load_state('networkidle')` (pain-point.md Gap 7): structurally
        # guaranteed to be flaky/hang-prone per Playwright's own documentation, not a heuristic
        # guess — a hard error like the other structurally-provable checks above.
        errors.extend(cls._discouraged_networkidle_wait(tree))

        return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}
