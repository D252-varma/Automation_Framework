from typing import Any, Dict
from playwright.sync_api import sync_playwright, Playwright, Browser, BrowserContext, APIRequestContext
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("browser_manager")

class BrowserManager:
    """Manages the startup, teardown, and context creation of the Playwright browser instances."""
    
    def __init__(self):
        self.playwright: Playwright = None
        self.browser: Browser = None
        self._playwright_context = None

    def start_playwright(self) -> None:
        """Starts the Playwright process synchronization context."""
        if not self.playwright:
            try:
                logger.info("Initializing Playwright engine...")
                self._playwright_context = sync_playwright()
                self.playwright = self._playwright_context.start()
                logger.info("Playwright engine initialized successfully.")
            except Exception as e:
                logger.error(f"Failed to start Playwright: {e}", exc_info=True)
                raise RuntimeError(f"Playwright initialization failed: {e}")

    def stop_playwright(self) -> None:
        """Stops the Playwright session and closes active browser instances."""
        try:
            if self.browser:
                logger.info("Closing active browser instance...")
                self.browser.close()
                self.browser = None
            if self._playwright_context:
                logger.info("Stopping Playwright engine...")
                self._playwright_context.__exit__(None, None, None)
                self.playwright = None
                self._playwright_context = None
                logger.info("Playwright engine stopped.")
        except Exception as e:
            logger.error(f"Error while stopping Playwright: {e}", exc_info=True)

    def _get_browser_type(self) -> Any:
        """Retrieves Playwright browser type constructor based on config."""
        browser_name = ConfigManager.get("browser", "chromium").lower()
        if browser_name == "firefox":
            return self.playwright.firefox
        elif browser_name == "webkit":
            return self.playwright.webkit
        else:
            return self.playwright.chromium

    @staticmethod
    def _resolve_launch_options() -> Dict[str, Any]:
        """Resolves headless/slow_mo the same way for both a regular launch and a persistent
        context launch, so the two code paths never drift apart."""
        import sys
        headed_config = ConfigManager.get("execution.headed")
        if headed_config is not None:
            headless = not headed_config
        elif "--headed" in sys.argv:
            headless = False
        else:
            headless = ConfigManager.get("headless", True)

        slow_mo = ConfigManager.get("execution.slow_mo", 0)
        return {"headless": headless, "slow_mo": slow_mo}

    @staticmethod
    def _resolve_context_options() -> Dict[str, Any]:
        """Resolves viewport/timeout/browser_profile (locale/timezone/UA/permissions/headers)
        the same way for both a regular context and a persistent context."""
        viewport_width = ConfigManager.get("viewport.width", 1280)
        viewport_height = ConfigManager.get("viewport.height", 720)
        timeout = ConfigManager.get("timeout", 30000)

        default_user_agent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        user_agent = ConfigManager.get("browser_profile.user_agent", default_user_agent)
        locale = ConfigManager.get("browser_profile.locale")
        timezone_id = ConfigManager.get("browser_profile.timezone_id")
        permissions = ConfigManager.get("browser_profile.permissions")
        extra_http_headers = ConfigManager.get("browser_profile.extra_http_headers")

        options: Dict[str, Any] = {
            "viewport": {"width": viewport_width, "height": viewport_height},
            "user_agent": user_agent,
        }
        if locale:
            options["locale"] = locale
        if timezone_id:
            options["timezone_id"] = timezone_id
        if permissions:
            options["permissions"] = permissions
        return {"context_args": options, "timeout": timeout, "extra_http_headers": extra_http_headers}

    def _launch_browser(self) -> Browser:
        """Launches the actual browser instance (if not already launched)."""
        if self.browser:
            return self.browser

        browser_type = self._get_browser_type()
        launch_options = self._resolve_launch_options()

        try:
            logger.info(f"Launching browser instance: '{browser_type.name}' (headless={launch_options['headless']}, slow_mo={launch_options['slow_mo']}ms)...")
            self.browser = browser_type.launch(**launch_options)
            return self.browser
        except Exception as e:
            logger.error(f"Failed to launch browser of type '{browser_type.name}': {e}", exc_info=True)
            raise

    def create_context(self, record_video_dir: Any = None, record_har_path: Any = None, storage_state: Any = None) -> BrowserContext:
        """Creates a browser context with project-specific viewport and default timeouts.

        `storage_state`, when given a path from SessionManager.get_fresh_state_path(), restores a
        previously-saved authenticated session (cookies + localStorage) instead of starting from a
        logged-out context. See core/session_manager.py.
        """
        self.start_playwright()
        browser = self._launch_browser()

        resolved = self._resolve_context_options()
        context_args = dict(resolved["context_args"])
        timeout = resolved["timeout"]
        extra_http_headers = resolved["extra_http_headers"]

        try:
            logger.info(f"Creating browser context (viewport: {context_args['viewport']}, timeout: {timeout}ms)...")
            if record_video_dir:
                context_args["record_video_dir"] = record_video_dir
            if record_har_path:
                context_args["record_har_path"] = record_har_path
            if storage_state:
                context_args["storage_state"] = storage_state
                logger.info(f"Restoring browser context from saved session state: '{storage_state}'")

            context = browser.new_context(**context_args)
            if extra_http_headers:
                context.set_extra_http_headers(extra_http_headers)
            context.set_default_timeout(timeout)
            context.set_default_navigation_timeout(timeout)
            return context
        except Exception as e:
            logger.error(f"Failed to create browser context: {e}", exc_info=True)
            raise

    def create_persistent_context(self, user_data_dir: str, record_video_dir: Any = None, record_har_path: Any = None) -> BrowserContext:
        """
        Launches a persistent browser context rooted at user_data_dir (cookies, localStorage,
        IndexedDB, and disk cache all persist across runs — the "Persistent Browser Profile"
        option from changes2.md), instead of a fresh in-memory context each time.

        Opt-in via browser_profile.persistent: true (see conftest.py's browser_context fixture);
        default behavior (create_context()) is unchanged. A persistent context has no separate
        Browser object — Playwright manages the browser process as part of the context itself —
        so stop_playwright() needs no change (it only ever closes self.browser if one was set).
        """
        self.start_playwright()
        browser_type = self._get_browser_type()
        launch_options = self._resolve_launch_options()
        resolved = self._resolve_context_options()
        context_args = dict(resolved["context_args"])
        timeout = resolved["timeout"]
        extra_http_headers = resolved["extra_http_headers"]

        if extra_http_headers:
            context_args["extra_http_headers"] = extra_http_headers
        if record_video_dir:
            context_args["record_video_dir"] = record_video_dir
        if record_har_path:
            context_args["record_har_path"] = record_har_path

        try:
            logger.info(f"Launching persistent context at '{user_data_dir}' (headless={launch_options['headless']})...")
            context = browser_type.launch_persistent_context(user_data_dir, **launch_options, **context_args)
            context.set_default_timeout(timeout)
            context.set_default_navigation_timeout(timeout)
            return context
        except Exception as e:
            logger.error(f"Failed to launch persistent context at '{user_data_dir}': {e}", exc_info=True)
            raise

    def create_api_context(self) -> APIRequestContext:
        """Creates an API request context using the environment's base URL."""
        self.start_playwright()
        
        api_mode = ConfigManager.get("api_mode", "real")
        if api_mode == "mock":
            base_url = "http://localhost:8089"
        else:
            base_url = ConfigManager.get("base_url")
        
        try:
            logger.info(f"Creating Playwright APIRequestContext (base_url: '{base_url}', mode: '{api_mode}')...")
            api_context = self.playwright.request.new_context(
                base_url=base_url
            )
            return api_context
        except Exception as e:
            logger.error(f"Failed to create APIRequestContext: {e}", exc_info=True)
            raise
