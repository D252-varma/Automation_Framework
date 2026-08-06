import json
import re
from pathlib import Path
from typing import Any, Dict
from playwright.sync_api import Page, Locator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from core.screenshot_strategy_engine import ScreenshotStrategyEngine
from core.exceptions import BusinessConstraintException

class BasePage:
    """Base Page class defining common actions and element repository resolving."""

    def __init__(self, page: Page):
        self.page = page
        from core.eil import ExecutionIntelligenceLayer
        from core.human_behavior_engine import HumanBehaviorEngine
        self.eil = ExecutionIntelligenceLayer(page)
        self.human = HumanBehaviorEngine(page)
        self.logger = LoggerManager.get_logger(self.__class__.__name__)
        self.locators = self._load_locators()
        self._record_dependency_files()
        self.handle_cookie_consent()

    def _record_dependency_files(self) -> None:
        """Records which page-object module and element_repository file this page object pulled
        its locators from, onto the browser context so conftest.py's teardown can attribute a
        test's dependency footprint (Smart Rerun — see core/impact_analyzer.py). Best-effort: a
        page object with no repository file yet, or a context without the tracking list, must
        never block a real test action."""
        try:
            import inspect
            root_dir = Path(__file__).parent.parent
            if not hasattr(self.page.context, "dependency_files"):
                self.page.context.dependency_files = set()

            module_file = inspect.getfile(self.__class__)
            try:
                rel_module = str(Path(module_file).resolve().relative_to(root_dir))
                self.page.context.dependency_files.add(rel_module)
            except ValueError:
                pass  # page object defined outside the framework root; nothing useful to track

            if self._repo_path is not None:
                try:
                    rel_repo = str(self._repo_path.resolve().relative_to(root_dir))
                    self.page.context.dependency_files.add(rel_repo)
                except ValueError:
                    pass
        except Exception as e:
            self.logger.debug(f"Failed to record dependency files for Smart Rerun: {e}")

    # Covers common consent-management-platform button id/class conventions (OneTrust, Cookiebot,
    # Osano, generic GDPR banners) in addition to plain text matching, since a raw text selector
    # alone misses a lot of real-world cookie banners.
    COOKIE_CONSENT_SELECTORS = [
        "#onetrust-accept-btn-handler",
        "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
        "#accept-cookie-consent",
        "[data-testid*='cookie'] button:has-text('Accept')",
        "button:has-text('Accept all')",
        "button:has-text('Accept All')",
        "button:has-text('Allow all')",
        "button:has-text('Allow All')",
        "button:has-text('I Agree')",
        "button:has-text('I agree')",
        "button:has-text('Got it')",
        "button:has-text('Accept')",
    ]

    def handle_cookie_consent(self) -> None:
        """Accepts the cookie-consent banner if one is present on the page. Called on every
        BasePage construction and again after every navigate() — a consent banner can reappear
        on later navigations even if it was dismissed once earlier in the session."""
        try:
            combined_selector = ", ".join(self.COOKIE_CONSENT_SELECTORS)

            # Fast check with a short timeout to see if any banner buttons exist
            btn = self.page.locator(combined_selector).first
            try:
                btn.wait_for(state="visible", timeout=1500)
                if btn.is_visible():
                    self.logger.info("Cookie Consent: Found cookie banner button. Clicking to accept...")
                    btn.click()
                    self.page.wait_for_timeout(500)  # Short wait for transition
            except Exception:
                pass
        except Exception as e:
            self.logger.debug(f"Cookie Consent: Check bypassed ({e})")

    def _load_locators(self) -> Dict[str, Any]:
        """Dynamically loads the locator JSON repository mapping the subclass name."""
        # Convert CamelCase class name to snake_case (e.g. LoginPage -> login_page)
        class_name = self.__class__.__name__
        snake_name = re.sub(r'(?<!^)(?=[A-Z])', '_', class_name).lower()
        
        repo_dir = Path(__file__).parent.parent / "element_repository"
        repo_path = repo_dir / f"{snake_name}.json"
        
        if not repo_path.exists() and snake_name.endswith("_page"):
            alt_name = snake_name[:-5]
            alt_path = repo_dir / f"{alt_name}.json"
            if alt_path.exists():
                repo_path = alt_path

        self._repo_path = repo_path

        if repo_path.exists():
            try:
                with open(repo_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.logger.info(f"Loaded locator repository: '{repo_path.name}' ({len(data)} items)")
                    return data
            except Exception as e:
                self.logger.error(f"Failed to parse locator repository '{repo_path.name}': {e}", exc_info=True)
                return {}
        else:
            self.logger.warning(f"Locator repository file not found: '{repo_path.name}'. Subclass page actions may fail.")
            return {}

    def _extract_locator_str(self, locator_entry: Any) -> str:
        """Helper to extract a string locator expression from old/new JSON formats."""
        if not locator_entry:
            return ""
        if isinstance(locator_entry, str):
            return locator_entry
        if isinstance(locator_entry, dict):
            if "value" in locator_entry:
                return self._extract_locator_str(locator_entry["value"])
            preferred = locator_entry.get("preferred")
            if preferred:
                return self._extract_locator_str(preferred)
            locator_field = locator_entry.get("locator")
            if locator_field:
                return self._extract_locator_str(locator_field)
        return ""

    def get_element(self, element_name: str, **kwargs) -> Locator:
        """
        Retrieves the preferred Playwright Locator for the named element from the page's JSON repository.
        Interpolates kwargs if they exist (supporting dynamic locators).
        """
        if element_name not in self.locators:
            err_msg = f"Element '{element_name}' is not registered in the locator repository of '{self.__class__.__name__}'"
            self.logger.error(err_msg)
            raise KeyError(err_msg)
            
        entry = self.locators[element_name]
        locator_str = self._extract_locator_str(entry)
        
        # Interpolate variables if dynamic locator
        if kwargs:
            try:
                locator_str = locator_str.format(**kwargs)
            except Exception as e:
                self.logger.warning(f"Failed to interpolate locator '{locator_str}' with params {kwargs}: {e}")
                
        return self._parse_and_build_locator(locator_str)

    def _execute_with_healing(self, element_name: str, action_fn, action_type: str = "interact", **kwargs):
        """
        Executes a Playwright action function on the element.
        If the interaction fails, it heals by attempting fallbacks sequentially.
        """
        if element_name not in self.locators:
            err_msg = f"Element '{element_name}' is not registered in the locator repository of '{self.__class__.__name__}'"
            self.logger.error(err_msg)
            raise KeyError(err_msg)

        from core.locator_tracker import LocatorTracker
        from core.recovery_engine import RecoveryEngine

        raw_candidates = self._get_candidates(element_name)
        if not raw_candidates:
            raise KeyError(f"No locator definitions found for element '{element_name}'")
            
        candidates = LocatorTracker.get_sorted_candidates(element_name, raw_candidates)
        self.eil.validate_browser_state()
        last_error = None
        for idx, loc_str in enumerate(candidates):
            try:
                actual_loc_str = loc_str.format(**kwargs) if kwargs else loc_str
            except Exception as e:
                self.logger.warning(f"Failed to interpolate locator '{loc_str}': {e}")
                actual_loc_str = loc_str
                
            try:
                if idx > 0:
                     self.logger.warning(
                         f"Dynamic Healing: Locator attempt failed. "
                         f"Attempting fallback [{idx}]: {actual_loc_str}"
                     )
                locator = self._parse_and_build_locator(actual_loc_str)
                # Wait for candidate to become visible (5000ms for preferred, 1000ms for fallbacks)
                wait_timeout = 5000 if idx == 0 else 1000
                try:
                    locator.wait_for(state="visible", timeout=wait_timeout)
                except Exception:
                    raise TimeoutError(f"Candidate not visible: {actual_loc_str} (waited {wait_timeout}ms)")
                
                # Dynamic action highlighting for headed visual debugging
                if ConfigManager.get("execution.highlight_actions", False):
                    try:
                        locator.highlight()
                        self.page.wait_for_timeout(300)
                    except Exception:
                        pass

                result = action_fn(locator)
                LocatorTracker.track_success(element_name, loc_str)
                
                import datetime
                if not hasattr(self.page.context, "action_log"):
                    self.page.context.action_log = []
                self.page.context.action_log.append({
                    "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                    "element": element_name,
                    "locator": actual_loc_str,
                    "action": "click" if "click" in str(action_fn) else "fill" if "fill" in str(action_fn) else "action",
                    "status": "SUCCESS",
                    "healed": idx > 0
                })
                if idx > 0:
                    self.logger.info(f"Self-Healing: Fallback locator [{idx}] succeeded. Committing change to repository.")
                    self._heal_repository_file(element_name, loc_str)
                return result
            except Exception as e:
                LocatorTracker.track_failure(element_name, loc_str)
                import datetime
                if not hasattr(self.page.context, "action_log"):
                    self.page.context.action_log = []
                self.page.context.action_log.append({
                    "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                    "element": element_name,
                    "locator": actual_loc_str,
                    "action": "click" if "click" in str(action_fn) else "fill" if "fill" in str(action_fn) else "action",
                    "status": "FAILED",
                    "error": str(e)
                })
                self.logger.warning(f"Attempt failed for locator '{actual_loc_str}': {e}")
                last_error = e
                
        # standard locators failed, invoke Recovery Strategy Engine
        self.logger.warning(f"Standard locators failed for '{element_name}'. Invoking Recovery Strategy Engine...")
        try:
            def retry_action():
                retry_loc = self._parse_and_build_locator(candidates[0].format(**kwargs) if kwargs else candidates[0])
                retry_loc.wait_for(state="visible", timeout=3000)
                return action_fn(retry_loc)
                
            if RecoveryEngine.attempt_recovery(self.page, last_error, element_name, candidates[0], retry_action):
                self.logger.info("Recovery Strategy Engine successfully recovered the interaction.")
                return retry_action()
        except Exception as recovery_err:
            self.logger.warning(f"Recovery Strategy Engine attempt failed: {recovery_err}")

        # standard locators failed, attempt fingerprint-based self-healing Fallback
        entry = self.locators.get(element_name)
        fingerprint = entry.get("fingerprint") if entry else None
        if fingerprint:
            self.logger.warning(f"Self-Healing: Standard locators failed. Initiating EIE Fingerprint Matching for '{element_name}'...")
            try:
                # Find best match xpath in the browser DOM
                js_script = """
                (target) => {
                    const isVisible = (el) => {
                        const style = window.getComputedStyle(el);
                        return el.offsetWidth > 0 && el.offsetHeight > 0 && style.visibility !== 'hidden' && style.display !== 'none';
                    };
                    const isInteractive = (el) => {
                        const tagName = el.tagName.toLowerCase();
                        const role = el.getAttribute('role') || '';
                        if (['input', 'button', 'select', 'textarea', 'a'].includes(tagName)) return true;
                        if (role === 'button' || role === 'link' || role === 'checkbox' || role === 'radio') return true;
                        if (el.hasAttribute('onclick') || typeof el.onclick === 'function') return true;
                        return false;
                    };
                    const getRelativeXpath = (el) => {
                        const tagName = el.tagName.toLowerCase();
                        const attributes = ['data-test', 'data-testid', 'id', 'name', 'placeholder', 'type', 'value', 'title', 'role', 'aria-label'];
                        for (const attr of attributes) {
                            if (el.hasAttribute(attr)) {
                                const val = el.getAttribute(attr);
                                if (val && !(attr === 'id' && (/\\d{4,}/.test(val) || /[a-f0-9]{8,}/.test(val)))) {
                                    return `//${tagName}[@${attr}='${val}']`;
                                }
                            }
                        }
                        const text = el.textContent ? el.textContent.trim() : '';
                        if (text && text.length < 50 && !text.includes('\\n')) {
                            const textClean = text.replace(/'/g, "\\\\'");
                            return `//${tagName}[contains(text(),'${textClean}')]`;
                        }
                        return null;
                    };
                    
                    const elements = Array.from(document.querySelectorAll('*')).filter(el => isInteractive(el) && isVisible(el));
                    const results = [];
                    for (const el of elements) {
                        const tagName = el.tagName.toLowerCase();
                        const role = el.getAttribute('role') || '';
                        const ariaLabel = el.getAttribute('aria-label') || '';
                        const testId = el.getAttribute('data-testid') || el.getAttribute('data-test') || el.getAttribute('data-qa') || '';
                        const name = el.getAttribute('name') || '';
                        const placeholder = el.getAttribute('placeholder') || '';
                        const visibleText = el.textContent ? el.textContent.trim() : '';
                        
                        let score = 0;
                        if (tagName === target.tag) score += 15;
                        if (role && role === target.role) score += 15;
                        if (ariaLabel && ariaLabel === target.aria_label) score += 20;
                        if (testId && testId === target.data_testid) score += 30;
                        if (name && name === target.name) score += 10;
                        if (placeholder && placeholder === target.placeholder) score += 10;
                        if (visibleText && target.visible_text && (visibleText.includes(target.visible_text) || target.visible_text.includes(visibleText))) score += 15;
                        
                        if (score > 25) {
                            const xpath = getRelativeXpath(el);
                            if (xpath) {
                                results.push({ xpath, score });
                            }
                        }
                    }
                    results.sort((a, b) => b.score - a.score);
                    return results.length > 0 ? results[0].xpath : null;
                }
                """
                matched_xpath = self.page.evaluate(js_script, fingerprint)
                if matched_xpath:
                    self.logger.warning(f"Self-Healing: EIE Fingerprint match found element via XPath: '{matched_xpath}'")
                    healed_locator_str = f"xpath={matched_xpath}"
                    locator = self._parse_and_build_locator(healed_locator_str)
                    locator.wait_for(state="visible", timeout=1000)
                    result = action_fn(locator)
                    
                    self.logger.info(f"Self-Healing: Fingerprint match succeeded. Committing change to repository.")
                    self._heal_repository_file(element_name, healed_locator_str)
                    return result
            except Exception as fingerprint_err:
                self.logger.error(f"Self-Healing: EIE Fingerprint matching failed: {fingerprint_err}")

        # Before giving up and reporting a generic locator timeout, check whether the real cause
        # is that the page itself is a maintenance/anti-bot-challenge page — those often only
        # settle into their final state a few seconds into a wait, so a check made right after
        # navigation can miss it while a check made here, right as we're about to fail anyway,
        # catches it reliably and reports the real reason instead of a misleading "element not
        # found".
        try:
            self.eil.validate_navigation()
        except BusinessConstraintException:
            raise

        self.logger.error(f"All locator attempts failed for '{element_name}'. Details: {last_error}")
        try:
            ScreenshotStrategyEngine.capture(
                self.page,
                action_type=action_type,
                execution_stage="failure",
                test_status="fail",
                name_prefix=f"{element_name}_failed",
            )
        except Exception:
            pass
        raise last_error

    def _heal_repository_file(self, element_name: str, working_locator_str: str) -> None:
        """Promotes a working fallback locator to preferred in JSON and updates documentation."""
        try:
            import datetime
            from core.execution_memory import ExecutionMemory
            prior = ExecutionMemory.get_value("healed_locators_success_rate", element_name, {}) or {}
            ExecutionMemory.update_key(
                "healed_locators_success_rate",
                element_name,
                {
                    "healed_count": int(prior.get("healed_count", 0)) + 1,
                    "last_healed_locator": working_locator_str,
                    "last_healed_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
            )
        except Exception as e:
            self.logger.debug(f"Failed to record healing event to ExecutionMemory: {e}")

        class_name = self.__class__.__name__
        snake_name = re.sub(r'(?<!^)(?=[A-Z])', '_', class_name).lower()
        
        repo_dir = Path(__file__).parent.parent / "element_repository"
        repo_path = repo_dir / f"{snake_name}.json"
        
        if not repo_path.exists() and snake_name.endswith("_page"):
            alt_name = snake_name[:-5]
            alt_path = repo_dir / f"{alt_name}.json"
            if alt_path.exists():
                repo_path = alt_path
                snake_name = alt_name
        
        if repo_path.exists():
            try:
                with open(repo_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                
                if element_name in data:
                    entry = data[element_name]
                    preferred = entry.get("preferred")
                    fallbacks = entry.setdefault("fallbacks", [])
                    
                    # Move old preferred to fallbacks if it's not already there
                    if preferred:
                        old_pref_val = self._extract_locator_str(preferred)
                        if old_pref_val and old_pref_val != working_locator_str:
                            # Avoid duplicates in fallbacks
                            if not any(self._extract_locator_str(fb) == old_pref_val for fb in fallbacks):
                                fallbacks.append(preferred)
                                
                    # Determine strategy for the new working locator
                    def parse_strategy(expr: str) -> str:
                        if "get_by_role" in expr: return "role"
                        elif "get_by_label" in expr: return "label"
                        elif "get_by_placeholder" in expr: return "placeholder"
                        elif "get_by_testid" in expr: return "testid"
                        elif "locator('#" in expr or "locator('input." in expr or "locator('button." in expr: return "css"
                        elif "//" in expr: return "relative_xpath"
                        return "css"
                        
                    entry["preferred"] = {
                        "strategy": parse_strategy(working_locator_str),
                        "value": working_locator_str,
                        "confidence": 85
                    }
                    
                    # Remove the working locator from fallbacks list to keep it clean
                    entry["fallbacks"] = [fb for fb in fallbacks if self._extract_locator_str(fb) != working_locator_str]
                    
                    # Save JSON
                    with open(repo_path, "w", encoding="utf-8") as f:
                        json.dump(data, f, indent=4)
                    
                    self.logger.info(f"Self-Healing: Successfully updated '{repo_path.name}' JSON with locator '{working_locator_str}' for element '{element_name}'.")
                    
                    # Force update the markdown file
                    from utilities.element_repository_builder import ElementRepositoryBuilder
                    ElementRepositoryBuilder.update_repository(snake_name, {}, force_update=True)
                    self.logger.info(f"Self-Healing: Successfully updated element repository markdown file: 'element_repository/docs/{snake_name}.md'")
            except Exception as e:
                self.logger.error(f"Failed to update healed locator in repository: {e}")

    def _parse_and_build_locator(self, locator_str: str) -> Locator:
        """Parses a locator expression from the repository and instantiates the Playwright Locator."""
        self.logger.debug(f"Parsing locator expression: {locator_str}")
        
        # 1. Match any get_by_* selector (get_by_role, get_by_text, get_by_label, etc.)
        # Supports the main string argument and optional parameters (like exact=True or {name: 'Login'})
        get_by_match = re.match(
            r"(get_by_role|get_by_label|get_by_placeholder|get_by_text|get_by_alt_text|get_by_title|get_by_testid|get_by_test_id)\s*\(\s*(['\"])(.*?)\2\s*(?:,\s*(.+))?\)",
            locator_str
        )
        if get_by_match:
            method_name = get_by_match.group(1)
            main_val = get_by_match.group(3)
            opts_str = get_by_match.group(4)
            options = {}
            
            if opts_str:
                opts_str = opts_str.strip()
                if opts_str.startswith("{") and opts_str.endswith("}"):
                    # JavaScript object conversion: { name: 'Login', exact: true } -> {"name": "Login", "exact": true}
                    opts_json = re.sub(r"([a-zA-Z_]\w*)\s*:", r'"\1":', opts_str)
                    opts_json = opts_json.replace("'", '"')
                    opts_json = re.sub(r":\s*true\b", ": true", opts_json)
                    opts_json = re.sub(r":\s*false\b", ": false", opts_json)
                    opts_json = re.sub(r":\s*null\b", ": null", opts_json)
                    try:
                        options = json.loads(opts_json)
                    except Exception as e:
                        self.logger.warning(f"Failed to parse JS-style options '{opts_str}': {e}")
                else:
                    # Python-style kwargs matching: name='Login', exact=True
                    kwargs_matches = re.findall(r"(\w+)\s*=\s*(['\"])(.*?)\2", opts_str)
                    for k, _, v in kwargs_matches:
                        options[k] = v
                    bool_matches = re.findall(r"(\w+)\s*=\s*(True|False|None)", opts_str)
                    for k, v in bool_matches:
                        if v == "True":
                            options[k] = True
                        elif v == "False":
                            options[k] = False
                        else:
                            options[k] = None
            
            # Dynamically call the corresponding Playwright Page method
            if method_name == "get_by_role":
                return self.page.get_by_role(main_val, **options)
            elif method_name == "get_by_label":
                return self.page.get_by_label(main_val, **options)
            elif method_name == "get_by_placeholder":
                return self.page.get_by_placeholder(main_val, **options)
            elif method_name == "get_by_text":
                return self.page.get_by_text(main_val, **options)
            elif method_name == "get_by_alt_text":
                return self.page.get_by_alt_text(main_val, **options)
            elif method_name == "get_by_title":
                return self.page.get_by_title(main_val, **options)
            elif method_name in ("get_by_testid", "get_by_test_id"):
                return self.page.get_by_test_id(main_val, **options)
 
        # 2. Match explicit locator() call
        locator_match = re.match(r"locator\s*\(\s*(['\"])(.*?)\1\s*\)", locator_str)
        if locator_match:
            selector = locator_match.group(2)
            return self.page.locator(selector)
 
        # 3. Fallback to default page.locator
        return self.page.locator(locator_str)
 
    def navigate(self, path: str = "") -> None:
        """Navigates to the active environment's URL with the specified subpath."""
        base_url = ConfigManager.get("base_url")
        url = f"{base_url}{path}" if path.startswith("/") or not path else f"{base_url}/{path}"
        self.logger.info(f"Navigating browser to: '{url}'")
        try:
            ScreenshotStrategyEngine.capture(self.page, action_type="navigate", execution_stage="before_action", name_prefix="navigate_before")
            self.page.goto(url)
            self.handle_cookie_consent()
            # Fail loudly and immediately if the landing page is a maintenance/anti-bot
            # challenge page instead of letting weak downstream checks silently "pass" a run
            # that never actually reached real content.
            self.eil.validate_navigation()
            self.human.reading_pause()
            ScreenshotStrategyEngine.capture(self.page, action_type="navigate", execution_stage="after_action", name_prefix="navigate_after")
        except Exception as e:
            self.logger.error(f"Navigation to '{url}' failed: {e}", exc_info=True)
            raise
 
    def click(self, element_name: str, **kwargs) -> None:
        """Clicks the specified element resolved from the repository with healing."""
        self.logger.info(f"Clicking element: '{element_name}'")
        ScreenshotStrategyEngine.capture(self.page, action_type="click", execution_stage="before_action", name_prefix=f"{element_name}_click_before", locator=element_name)
        self._execute_with_healing(element_name, lambda loc: self.human.human_click(loc), action_type="click", **kwargs)
        ScreenshotStrategyEngine.capture(self.page, action_type="click", execution_stage="after_action", name_prefix=f"{element_name}_click_after", locator=element_name)
 
    def fill(self, element_name: str, value: str, **kwargs) -> None:
        """Fills the specified element resolved from the repository with healing. Credentials masked in logs."""
        is_sensitive = any(term in element_name.lower() for term in ["password", "token", "secret", "cred"])
        log_val = "********" if is_sensitive else f"'{value}'"
        self.logger.info(f"Filling element: '{element_name}' with value {log_val}")
        ScreenshotStrategyEngine.capture(self.page, action_type="fill", execution_stage="before_action", name_prefix=f"{element_name}_fill_before", locator=element_name)
        self._execute_with_healing(element_name, lambda loc: self.human.human_type(loc, value), action_type="fill", **kwargs)
        ScreenshotStrategyEngine.capture(self.page, action_type="fill", execution_stage="after_action", name_prefix=f"{element_name}_fill_after", locator=element_name)
 
    def get_text(self, element_name: str, **kwargs) -> str:
        """Retrieves text content from the specified element with healing."""
        self.logger.info(f"Getting text from element: '{element_name}'")
        return self._execute_with_healing(element_name, lambda loc: loc.text_content() or "", **kwargs)
 
    def is_visible(self, element_name: str, **kwargs) -> bool:
        """Checks if the specified element is visible on the page by trying preferred then fallbacks."""
        self.logger.debug(f"Checking visibility of element: '{element_name}'")
        try:
            candidates = self._get_candidates(element_name)
        except KeyError:
            return False
            
        for loc_str in candidates:
            try:
                actual_loc_str = loc_str.format(**kwargs) if kwargs else loc_str
                locator = self._parse_and_build_locator(actual_loc_str)
                if locator.is_visible():
                    return True
            except Exception:
                continue
        return False

    def _get_candidates(self, element_name: str) -> list:
        if element_name not in self.locators:
            err_msg = f"Element '{element_name}' is not registered in the locator repository of '{self.__class__.__name__}'"
            self.logger.error(err_msg)
            raise KeyError(err_msg)
            
        entry = self.locators[element_name]
        if isinstance(entry, dict) and ("value" in entry or "type" in entry) and "preferred" not in entry and "locator" not in entry:
            preferred = entry
        else:
            preferred = entry.get("preferred") or entry.get("locator", "") if isinstance(entry, dict) else entry
            
        fallbacks = entry.get("fallbacks", []) if isinstance(entry, dict) else []
        
        preferred_str = self._extract_locator_str(preferred)
        fallback_strs = [self._extract_locator_str(f) for f in fallbacks]
        
        candidates = [preferred_str] + fallback_strs
        candidates = [c for c in candidates if c]
        
        enable_absolute_xpath = ConfigManager.get("enable_absolute_xpath", False) or ConfigManager.get("locator.enable_absolute_xpath", False)
        debug_block = entry.get("debug", {}) if isinstance(entry, dict) else {}
        abs_xpath = debug_block.get("absolute_xpath") if isinstance(debug_block, dict) else None
        
        if enable_absolute_xpath and abs_xpath:
            abs_locator_str = f"locator('{abs_xpath}')" if not abs_xpath.startswith("locator") else abs_xpath
            candidates.append(abs_locator_str)
            
        return candidates
 
    def wait_for_element(self, element_name: str, state: str = "visible", **kwargs) -> None:
        """Waits for the element to reach a specific state with healing."""
        self.logger.info(f"Waiting for element '{element_name}' to be '{state}'")
        self._execute_with_healing(element_name, lambda loc: loc.wait_for(state=state), **kwargs)

    def get_table(self, table_name: str) -> "Table":
        """Returns a Table abstraction instance for the specified table element."""
        if table_name not in self.locators:
            raise KeyError(f"Table '{table_name}' is not registered in the locator repository.")
        return Table(self, table_name)

    def click_table_action(self, table_name: str, row_identifier: str, action_name: str, **kwargs) -> None:
        """Clicks an action control in a table row matched dynamically by row identifier with healing."""
        self.logger.info(f"Clicking action '{action_name}' for row '{row_identifier}' in table '{table_name}'")
        
        table_entry = self.locators.get(table_name, {})
        actions = table_entry.get("actions", {})
        if action_name not in actions:
            raise KeyError(f"Action '{action_name}' not defined for table '{table_name}'. Available actions: {list(actions.keys())}")
            
        action_entry = actions[action_name]
        
        preferred = action_entry.get("preferred")
        fallbacks = action_entry.get("fallbacks", [])
        
        preferred_str = self._extract_locator_str(preferred)
        fallback_strs = [self._extract_locator_str(f) for f in fallbacks]
        
        candidates = [preferred_str] + fallback_strs
        candidates = [c for c in candidates if c]
        
        # Absolute XPath handling for tables
        enable_absolute_xpath = ConfigManager.get("enable_absolute_xpath", False) or ConfigManager.get("locator.enable_absolute_xpath", False)
        debug_block = action_entry.get("debug", {})
        abs_xpath = debug_block.get("absolute_xpath") if isinstance(debug_block, dict) else None
        if enable_absolute_xpath and abs_xpath:
            abs_locator_str = f"locator('{abs_xpath}')" if not abs_xpath.startswith("locator") else abs_xpath
            candidates.append(abs_locator_str)
            
        last_error = None
        for idx, loc_str in enumerate(candidates):
            try:
                # Replace the parameterized row identifier
                actual_loc_str = loc_str.replace("{row_identifier}", row_identifier)
                if kwargs:
                    actual_loc_str = actual_loc_str.format(**kwargs)
            except Exception as e:
                self.logger.warning(f"Failed to interpolate table action locator '{loc_str}': {e}")
                actual_loc_str = loc_str
                
            try:
                if idx > 0:
                    self.logger.warning(f"Dynamic Healing: Table action failed. Attempting fallback [{idx}]: {actual_loc_str}")
                locator = self._parse_and_build_locator(actual_loc_str)
                ScreenshotStrategyEngine.capture(self.page, action_type="click", execution_stage="before_action", name_prefix=f"{table_name}_{action_name}_before", locator=actual_loc_str)
                locator.click()
                ScreenshotStrategyEngine.capture(self.page, action_type="click", execution_stage="after_action", name_prefix=f"{table_name}_{action_name}_after", locator=actual_loc_str)
                return
            except Exception as e:
                self.logger.warning(f"Table action locator attempt failed for '{actual_loc_str}': {e}")
                last_error = e
                
        self.logger.error(f"All table action locators failed for '{action_name}' on row '{row_identifier}'. Details: {last_error}")
        raise last_error

    def __getattr__(self, name: str) -> Any:
        """Dynamic method dispatcher for POM actions (perform_action_on_*, click_*, fill_*, select_*, check_*).
        Guarantees backwards compatibility and convention alignment across generated and handwritten test scripts.
        """
        prefixes = [
            ("perform_action_on_", "action"),
            ("click_", "click"),
            ("fill_", "fill"),
            ("select_", "select"),
            ("check_", "check"),
            ("get_", "get"),
        ]
        matched_prefix, action_type = None, None
        for pfx, act in prefixes:
            if name.startswith(pfx):
                matched_prefix, action_type = pfx, act
                break

        if not matched_prefix:
            raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}'")

        key = name[len(matched_prefix):]
        # Normalize key if needed or check in locators
        if key not in self.locators and (key + "_input") in self.locators:
            key = key + "_input"
        elif key not in self.locators and (key + "_button") in self.locators:
            key = key + "_button"

        if key in self.locators or hasattr(self, key):
            def dynamic_handler(*args, **kwargs):
                if action_type == "fill":
                    val = args[0] if args else kwargs.get("value", "")
                    return self.fill(key, str(val))
                elif action_type == "select":
                    opt = args[0] if args else kwargs.get("option", "")
                    if hasattr(self, "select_option"):
                        return self.select_option(key, str(opt))
                    return self.click(key)
                elif action_type == "check":
                    if hasattr(self, "check"):
                        return self.check(key)
                    return self.click(key)
                elif action_type == "action":
                    if args:
                        return self.fill(key, str(args[0]))
                    return self.click(key)
                else:
                    return self.click(key)

            return dynamic_handler

        raise AttributeError(f"'{self.__class__.__name__}' object has no attribute '{name}' and element '{key}' was not found in locators repository.")



class Table:
    """Abstraction layer representing a complex table or grid component."""
    def __init__(self, page: BasePage, table_name: str):
        self.page = page
        self.table_name = table_name

    def click_action(self, row_identifier: str, action: str) -> None:
        """Clicks the specified action button in a row matched by dynamic row identifier."""
        self.page.click_table_action(self.table_name, row_identifier, action)

