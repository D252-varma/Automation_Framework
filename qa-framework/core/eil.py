import time
import re
import yaml
from pathlib import Path
from playwright.sync_api import Page, Locator
from core.config_manager import ConfigManager

class EILValidationError(Exception):
    """Raised when flow validation fails and recovery is impossible."""
    pass

class EILBrowserCrashError(Exception):
    """Raised when the browser terminates, closes, or becomes unresponsive."""
    pass

class ExecutionIntelligenceLayer:
    """
    Execution Intelligence Layer (EIL) sits between Playwright execution and the Page Objects.
    It validates browser state, performs runtime context assertions, and executes recovery strategies.
    It loads recovery rules dynamically from configuration files and website_context.md.
    """
    
    def __init__(self, page: Page):
        self.page = page
        self.audit_log_path = Path(__file__).parent.parent / "logs" / "eil_recovery.log"
        self.audit_log_path.parent.mkdir(exist_ok=True)
        
        self.context_content = ""
        self.context_overrides = {}
        self._stored_elements = {}
        self.profiles = {}
        
        self._load_recovery_profiles()
        self._load_context()

    def _load_context(self) -> None:
        """Searches for website_context.md in multiple standard locations and reads it."""
        possible_paths = [
            Path(__file__).parent.parent.parent / "Web_context_files" / "website_context.md",
            Path(__file__).parent.parent / "artifacts" / "ui" / "website_context" / "website_context.md",
            Path(__file__).parent.parent.parent / "website_context.md",
            Path.cwd() / "website_context.md"
        ]
        
        for path in possible_paths:
            if path.exists():
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        self.context_content = f.read()
                    print(f"[EIL] Successfully loaded website_context.md from: {path}")
                    self._parse_context_rules()
                    return
                except Exception as e:
                    print(f"[EIL Warning] Failed to read website_context.md at {path}: {e}")
        
        print("[EIL Warning] website_context.md not found in any standard location. Running with default configuration rules.")

    def _parse_context_rules(self) -> None:
        """Parses website_context.md using regex heuristics and YAML block parsing to dynamically load rules."""
        if not self.context_content:
            return
            
        # Parse email inputs mentioned in markdown (e.g. placeholder `you@email.com`)
        email_match = re.search(r'`([^`@\s]+@[^`@\s]+\.[^`@\s]+)`', self.context_content)
        if email_match:
            self.context_overrides["email_placeholder"] = email_match.group(1)
            print(f"[EIL] Discovered dynamic email placeholder override: {email_match.group(1)}")
            
        # Parse password input elements mentioned in markdown (e.g. locator('#password'))
        pwd_match = re.search(r"locator\(['\"]#?([^'\"]+)['\"]\)", self.context_content)
        if pwd_match:
            self.context_overrides["password_selector"] = "#" + pwd_match.group(1)
            print(f"[EIL] Discovered dynamic password selector override: #{pwd_match.group(1)}")

        # Parse yaml code blocks for dynamic recovery profiles
        yaml_blocks = re.findall(r'```yaml\s*\n(.*?)\n```', self.context_content, re.DOTALL)
        for block in yaml_blocks:
            try:
                parsed_data = yaml.safe_load(block)
                if isinstance(parsed_data, dict):
                    profiles_to_merge = parsed_data.get("profiles", parsed_data)
                    if isinstance(profiles_to_merge, dict):
                        for k, v in profiles_to_merge.items():
                            if isinstance(v, dict) and "steps" in v:
                                self.profiles[k] = v
                                print(f"[EIL] Loaded dynamic recovery profile '{k}' from website_context.md")
            except Exception as e:
                print(f"[EIL Warning] Failed to parse yaml code block from website_context.md: {e}")

    def _load_recovery_profiles(self) -> None:
        """Loads recovery profiles configuration from recovery_profiles.yaml."""
        config_path = Path(__file__).parent.parent / "config" / "recovery_profiles.yaml"
        # Gap 4 (pain-point.md): this used to be a second, separately-hardcoded popup-dismiss
        # selector list that had quietly drifted from RecoveryEngine's own list — now shares the
        # same canonical default so there's one source of truth, still overridable per the
        # `popup_dismiss_selectors` key below.
        from core.recovery_engine import RecoveryEngine
        self.popup_dismiss_selectors = list(RecoveryEngine.POPUP_DISMISS_SELECTORS)

        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                self.profiles.update(data.get("profiles", {}))
                self.popup_dismiss_selectors = data.get("popup_dismiss_selectors", self.popup_dismiss_selectors)
                print(f"[EIL] Successfully loaded dynamic recovery profiles configuration from: {config_path}")
            except Exception as e:
                print(f"[EIL Warning] Failed to parse recovery_profiles.yaml: {e}")
        else:
            print(f"[EIL Warning] {config_path} not found. Running with hardcoded recovery profiles.")

    def log_recovery_decision(self, classification: str, action: str, result: str) -> None:
        """Appends EIL decision log entries to logs/eil_recovery.log."""
        import datetime
        timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] CLASSIFICATION: {classification} | ACTION: {action} | RESULT: {result}\n"
        try:
            with open(self.audit_log_path, "a", encoding="utf-8") as f:
                f.write(log_entry)
            print(f"[EIL Audit] {log_entry.strip()}")
        except Exception as e:
            print(f"[EIL Warning] Failed to write recovery log: {e}")

    def detect_and_handle_popups_or_dialogs(self) -> bool:
        """Auto-detects and dismisses advertisements, cookie, or subscription modal popups, and handles 500 error pages."""
        self.validate_browser_state()
        dismissed = False
        
        # Detect and handle known error pages. Patterns come from the active site's adapter
        # (config/sites/<site>.yaml -> known_error_patterns), with a small brand-neutral
        # default list used when the adapter declares none.
        generic_error_patterns = ["something went wrong", "internal server error", "please try again later"]
        error_patterns = ConfigManager.get_site_config().get("known_error_patterns") or generic_error_patterns
        try:
            page_content = self.page.content().lower()
            if any(pattern.lower() in page_content for pattern in error_patterns):
                print("[EIL] Known error page detected! Attempting to reload page for recovery...")
                self.page.reload()
                self.page.wait_for_load_state("domcontentloaded")
                self.page.wait_for_timeout(2000)
                dismissed = True
                self.log_recovery_decision("known_error_page", "reloaded page", "SUCCESS")
        except Exception as e:
            print(f"[EIL Warning] Error during error-page detection/reload: {e}")
            
        for selector in self.popup_dismiss_selectors:
            try:
                elem = self.page.locator(selector).first
                if elem.is_visible():
                    print(f"[EIL] Popup/overlay detected. Dismissing via selector: '{selector}'")
                    elem.click()
                    self.page.wait_for_timeout(500)
                    dismissed = True
                    self.log_recovery_decision("popup_detected", f"dismissed overlay using '{selector}'", "SUCCESS")
            except Exception:
                pass
        return dismissed

    # Anti-bot / security-challenge pages (Cloudflare, Akamai, PerimeterX, generic WAFs). If the
    # target site ever serves one of these, the run must fail loudly and explicitly rather than
    # limp through on a blocked page — every downstream locator/assertion would either time out
    # confusingly or, worse, pass trivially against permissive checks (e.g. a wildcard URL
    # pattern), reporting a false "PASSED" for a test that never actually executed.
    BOT_CHALLENGE_INDICATORS = [
        "sorry, you have been blocked",
        "attention required",
        "checking your browser before accessing",
        "please stand by, while we are checking your browser",
        "verify you are a human",
        "are you a robot",
        "unusual traffic",
        "access denied",
        "ray id",
        "px-captcha",
        "captcha-delivery",
    ]

    def validate_navigation(self, expected_url_contains: str = "") -> None:
        """Checks for anomalies such as unexpected redirects, maintenance pages, or anti-bot
        security-challenge pages. Raises BusinessConstraintException for a bot-challenge page
        (a known, non-code-defect production condition — see core/exceptions.py) and
        EILValidationError for a maintenance page."""
        self.validate_browser_state()
        current_url = self.page.url.lower()

        base_url = ConfigManager.get("base_url", "")
        base_domain = ""
        if base_url:
            from urllib.parse import urlparse
            base_domain = urlparse(base_url).netloc.lower()
            if base_domain.startswith("www."):
                base_domain = base_domain[4:]

        is_target_site = (base_domain and base_domain in current_url) or "localhost" in current_url

        try:
            page_content = self.page.content().lower()
        except Exception:
            page_content = ""

        # 1. Anti-bot / security-challenge page detection. The built-in list covers common
        # WAF/CDN challenge pages; a site adapter can extend it with site-specific indicators
        # via config/sites/<site>.yaml -> bot_challenge_indicators (same pattern as
        # known_error_patterns).
        site_indicators = ConfigManager.get_site_config().get("bot_challenge_indicators", [])
        challenge_indicators = self.BOT_CHALLENGE_INDICATORS + list(site_indicators)
        if is_target_site and page_content:
            for indicator in challenge_indicators:
                if indicator in page_content:
                    from core.exceptions import BusinessConstraintException
                    self.log_recovery_decision("bot_challenge_detected", f"matched '{indicator}' on URL: {current_url}", "FAILED")
                    raise BusinessConstraintException(
                        f"EIL Blockage: target site returned an anti-bot/security-challenge page "
                        f"(matched '{indicator}'). Automation cannot proceed past this checkpoint — "
                        f"this is a site-side block, not a defect in the generated flow."
                    )

        # 2. Maintenance Page Detection
        maintenance_indicators = ["maintenance", "service unavailable", "under construction", "temporarily down"]
        if is_target_site and page_content:
            for indicator in maintenance_indicators:
                if indicator in page_content:
                    self.log_recovery_decision("maintenance_page_detected", f"matched '{indicator}' on URL: {current_url}", "FAILED")
                    raise EILValidationError(f"EIL Blockage: Landing page indicates maintenance mode ('{indicator}')!")

        # 3. Redirect/Navigation Anomaly check
        if expected_url_contains and expected_url_contains.lower() not in current_url:
            self.log_recovery_decision(
                "redirect_detected", 
                f"expected url matching '{expected_url_contains}', but currently on '{current_url}'", 
                "WARNING"
            )

    def validate_browser_state(self) -> None:
        """Verifies that the browser is active, open, and responsive. Fails fast on crash."""
        if not self.page:
            raise EILBrowserCrashError("EIL FATAL: Browser page object is None!")
        
        try:
            is_closed = self.page.is_closed()
            if is_closed:
                raise EILBrowserCrashError("EIL FATAL: Playwright Browser page was closed unexpectedly!")
            self.page.evaluate("1 + 1")
        except Exception as e:
            if isinstance(e, EILBrowserCrashError):
                raise e
            raise EILBrowserCrashError(f"EIL FATAL: Browser crashed or became unresponsive! Details: {e}")

    def validate_flow_landmark(self, landmark_name: str, locator: Locator, expected_visible: bool = True) -> None:
        """Asserts that a critical page landmark matches the expected UI flow state."""
        self.validate_browser_state()
        
        try:
            is_visible = locator.is_visible()
            if is_visible != expected_visible:
                status = "visible" if expected_visible else "hidden"
                raise EILValidationError(
                    f"EIL Flow Validation Failed: Landmark '{landmark_name}' was expected to be {status}, "
                    f"but is_visible() returned {is_visible}."
                )
            print(f"[EIL] Flow Validation Passed: Landmark '{landmark_name}' state matches expectation ({is_visible}).")
        except Exception as e:
            if isinstance(e, EILValidationError):
                raise e
            raise EILValidationError(f"EIL Flow Validation failed for landmark '{landmark_name}': {e}")

    def attempt_recovery(self, issue_type: str, original_idx: int = -1) -> bool:
        """
        Dynamically executes recovery steps mapped to the issue trigger profile.
        Project independent and fully configurable.
        """
        self.validate_browser_state()
        print(f"[EIL] Dynamic Runtime Recovery Initiated. Trigger: {issue_type.upper()}")
        
        profile = self.profiles.get(issue_type)
        if not profile:
            print(f"[EIL Warning] No dynamic recovery profile mapped for trigger: '{issue_type}'")
            return False
            
        steps = profile.get("steps", [])
        if not steps:
            print(f"[EIL Warning] Profile '{issue_type}' has no configured recovery steps.")
            return False
            
        try:
            for step_num, step in enumerate(steps, 1):
                action = step.get("action")
                print(f"[EIL Recovery] Running step {step_num}: {action}...")
                
                if action == "find_elements":
                    elements_list = []
                    role = step.get("role")
                    text_regex = step.get("text_regex")
                    
                    if role and text_regex:
                        loc = self.page.get_by_role(role).filter(has_text=re.compile(text_regex))
                        count = loc.count()
                        if count > 0:
                            elements_list = [loc.nth(i) for i in range(count)]
                            print(f"[EIL Recovery] Found {count} elements matching role '{role}' and text_regex '{text_regex}'")
                    
                    if not elements_list:
                        for sel in step.get("selectors", []):
                            loc = self.page.locator(sel)
                            count = loc.count()
                            if count > 0:
                                elements_list = [loc.nth(i) for i in range(count)]
                                print(f"[EIL Recovery] Found {count} elements using selector: '{sel}'")
                                break
                                
                    self._stored_elements[step.get("store_as")] = elements_list
                    
                elif action == "iterate_alternatives":
                    elements_list = self._stored_elements.get(step.get("elements"), [])
                    if not elements_list:
                        print("[EIL Recovery Warning] No stored elements list found for iteration.")
                        return False
                        
                    for i in range(len(elements_list)):
                        if i == original_idx:
                            continue
                            
                        print(f"[EIL Recovery] Evaluating loop alternative at index {i}...")
                        sub_steps_ok = True
                        
                        for sub in step.get("sub_steps", []):
                            sub_action = sub.get("action")
                            try:
                                if sub_action == "click":
                                    elements_list[i].click()
                                elif sub_action == "wait":
                                    self.page.wait_for_timeout(sub.get("timeout", 1000))
                                elif sub_action == "click_first_visible":
                                    clicked_sub = False
                                    for sub_sel in sub.get("selectors", []):
                                        loc = self.page.locator(sub_sel)
                                        if loc.count() > 0 and loc.first.is_visible():
                                            loc.first.click()
                                            self.page.wait_for_timeout(sub.get("timeout", 1000))
                                            clicked_sub = True
                                            break
                                    if not clicked_sub:
                                        fallback_role = sub.get("fallback_role")
                                        fallback_text_regex = sub.get("fallback_text_regex")
                                        if fallback_role and fallback_text_regex:
                                            btn_loc = self.page.get_by_role(fallback_role).filter(has_text=re.compile(fallback_text_regex))
                                            if btn_loc.count() > 0:
                                                btn_loc.first.click()
                                                self.page.wait_for_timeout(sub.get("timeout", 1000))
                                                clicked_sub = True
                                                
                                elif sub_action == "verify_enabled":
                                    verified = False
                                    for sub_sel in sub.get("selectors", []):
                                        loc = self.page.locator(sub_sel).first
                                        if loc.count() > 0 and loc.is_visible() and loc.is_enabled():
                                            verified = True
                                            break
                                    if not verified:
                                        raise EILValidationError("Verification target check failed.")
                            except Exception as sub_err:
                                print(f"[EIL Recovery Warning] Sub-step {sub_action} failed at element {i}: {sub_err}")
                                sub_steps_ok = False
                                break
                                
                        if sub_steps_ok:
                            self.log_recovery_decision(issue_type, f"recovered on alternative element index {i}", "SUCCESS")
                            return True
                            
                elif action == "fill":
                    selector = step.get("selector")
                    if "email" in selector.lower() and "email_placeholder" in self.context_overrides:
                        selector = f"input[placeholder*='{self.context_overrides['email_placeholder']}'], {selector}"
                    elif "password" in selector.lower() and "password_selector" in self.context_overrides:
                        selector = self.context_overrides["password_selector"]
                        
                    val_key = step.get("value_from_credential")
                    default_val = step.get("default_value")
                    val = ConfigManager.get_site_credential(val_key, default_val)
                    
                    loc = self.page.locator(selector).first
                    if loc.is_visible():
                        loc.fill("")
                        loc.type(val, delay=80)
                        
                elif action == "click":
                    selector = step.get("selector")
                    self.page.locator(selector).first.click()
                    
                elif action == "wait":
                    self.page.wait_for_timeout(step.get("timeout", 1000))
                    
                elif action == "navigate":
                    url = step.get("url")
                    if url:
                        self.page.goto(url)
                        
                elif action == "refresh":
                    self.page.reload()
                    
                elif action == "wait_for_selector":
                    selector = step.get("selector")
                    state = step.get("state", "visible")
                    timeout = step.get("timeout", 5000)
                    self.page.locator(selector).first.wait_for(state=state, timeout=timeout)
                    
                elif action == "dismiss_popup":
                    self.detect_and_handle_popups_or_dialogs()
                    
            # All steps completed successfully
            self.log_recovery_decision(issue_type, f"executed all recovery flow steps for {issue_type}", "SUCCESS")
            return True
            
        except Exception as err:
            self.log_recovery_decision(issue_type, f"error during dynamic execution: {err}", "FAILED")
            print(f"[EIL Recovery Warning] Dynamic recovery steps execution failed: {err}")
            
        return False
