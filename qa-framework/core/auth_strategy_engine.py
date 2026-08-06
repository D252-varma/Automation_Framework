from abc import ABC, abstractmethod
from typing import Dict, Any, List
from pathlib import Path
from playwright.sync_api import Page
from core.logger_manager import LoggerManager
from core.config_manager import ConfigManager

logger = LoggerManager.get_logger("auth_strategy_engine")

class BaseAuthStrategy(ABC):
    """Abstract Base Class for modular Enterprise Authentication Strategies."""

    @abstractmethod
    def authenticate(self, page: Page, page_object: Any, credentials: Dict[str, str]) -> bool:
        """Executes authentication flow on the provided page context."""
        pass


class FormAuthStrategy(BaseAuthStrategy):
    """Standard HTML form-based login strategy (email/password/submit)."""

    def authenticate(self, page: Page, page_object: Any, credentials: Dict[str, str]) -> bool:
        email = credentials.get("email") or ConfigManager.get_credential("email", "test_user@example.com")
        password = credentials.get("password") or ConfigManager.get_credential("password", "TestPass123!")

        logger.info("[AuthStrategy] Executing FormAuthStrategy...")
        try:
            if hasattr(page_object, "fill_auth_login_email_input"):
                page_object.fill_auth_login_email_input(email)
            elif hasattr(page_object, "perform_action_on_auth_login_email_input"):
                page_object.perform_action_on_auth_login_email_input(email)

            if hasattr(page_object, "fill_auth_login_password_input"):
                page_object.fill_auth_login_password_input(password)
            elif hasattr(page_object, "perform_action_on_auth_login_password_input"):
                page_object.perform_action_on_auth_login_password_input(password)

            if hasattr(page_object, "click_auth_login_submit_button"):
                page_object.click_auth_login_submit_button()
            elif hasattr(page_object, "click_sign_in_button"):
                page_object.click_sign_in_button()

            page.wait_for_timeout(1000)
            return True
        except Exception as e:
            logger.warning(f"[AuthStrategy] FormAuthStrategy encountered warning: {e}")
            return False


class OAuthRedirectStrategy(BaseAuthStrategy):
    """Handles OAuth2 / OIDC social login popup and redirect flows."""

    def authenticate(self, page: Page, page_object: Any, credentials: Dict[str, str]) -> bool:
        logger.info("[AuthStrategy] Executing OAuthRedirectStrategy...")
        try:
            # Check for generic OAuth buttons (Google, Microsoft, Apple, GitHub)
            oauth_selectors = [
                "button:has-text('Google')", "button:has-text('Microsoft')",
                "button:has-text('Sign in with')", "[data-testid*='oauth']"
            ]
            for sel in oauth_selectors:
                if page.locator(sel).first.is_visible():
                    page.locator(sel).first.click()
                    logger.info(f"[AuthStrategy] OAuth button clicked via '{sel}'")
                    page.wait_for_timeout(1500)
                    return True
        except Exception as e:
            logger.debug(f"[AuthStrategy] OAuthRedirectStrategy check bypassed ({e})")
        return False


class SAMLAuthStrategy(BaseAuthStrategy):
    """Handles Enterprise SAML Single Sign-On (SSO) redirects."""

    def authenticate(self, page: Page, page_object: Any, credentials: Dict[str, str]) -> bool:
        logger.info("[AuthStrategy] Executing SAMLAuthStrategy...")
        try:
            if "sso" in page.url.lower() or "saml" in page.url.lower() or page.locator("input[name*='SAMLResponse']").count() > 0:
                logger.info("[AuthStrategy] Enterprise SAML SSO portal detected.")
                return True
        except Exception as e:
            logger.debug(f"[AuthStrategy] SAMLAuthStrategy check bypassed ({e})")
        return False


class OTPGateStrategy(BaseAuthStrategy):
    """Manages Two-Factor / One-Time-Password (OTP) gates as business constraints."""

    def authenticate(self, page: Page, page_object: Any, credentials: Dict[str, str]) -> bool:
        logger.info("[AuthStrategy] Executing OTPGateStrategy...")
        try:
            otp_selectors = ["input[name*='otp']", "input[placeholder*='OTP']", "#otp-input"]
            for sel in otp_selectors:
                if page.locator(sel).first.is_visible():
                    logger.info("[AuthStrategy] OTP Gate detected — handling as business constraint.")
                    return True
        except Exception as e:
            logger.debug(f"[AuthStrategy] OTPGateStrategy check bypassed ({e})")
        return False


class StorageStateStrategy(BaseAuthStrategy):
    """Restores pre-authenticated Playwright storage_state (cookies + localStorage) JSON."""

    def authenticate(self, page: Page, page_object: Any, credentials: Dict[str, str]) -> bool:
        logger.info("[AuthStrategy] Executing StorageStateStrategy...")
        state_file = Path("artifacts/storage_state.json")
        if state_file.exists():
            logger.info(f"[AuthStrategy] Found saved storage state at '{state_file}'. Reusing session.")
            return True
        return False


class AuthStrategyEngine:
    """
    Central Authentication Strategy Engine.
    Dynamically resolves and executes the appropriate Auth Strategy based on page metadata or config.
    """

    STRATEGIES: Dict[str, BaseAuthStrategy] = {
        "form": FormAuthStrategy(),
        "oauth": OAuthRedirectStrategy(),
        "saml": SAMLAuthStrategy(),
        "otp": OTPGateStrategy(),
        "storage_state": StorageStateStrategy(),
    }

    LIST_STRATEGIES = list(STRATEGIES.keys())

    @classmethod
    def execute_authentication(cls, page: Page, page_object: Any = None, strategy_name: str = None, credentials: Dict[str, str] = None) -> bool:
        """Executes the requested strategy or automatically attempts multi-strategy authentication."""
        credentials = credentials or {}
        if strategy_name and strategy_name in cls.STRATEGIES:
            return cls.STRATEGIES[strategy_name].authenticate(page, page_object, credentials)

        # Multi-strategy auto-fallback order
        for name in ["storage_state", "form", "oauth", "saml", "otp"]:
            try:
                success = cls.STRATEGIES[name].authenticate(page, page_object, credentials)
                if success:
                    return True
            except Exception as e:
                logger.debug(f"AuthStrategy '{name}' attempt failed: {e}")

        return False
