import time
from pathlib import Path
from typing import Optional, Any, Dict
from playwright.sync_api import BrowserContext
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("session_manager")


class SessionManager:
    """
    Persists and reuses a Playwright `storage_state` (cookies + localStorage) across test runs
    so an authenticated test doesn't have to repeat a full login flow every time it starts.

    This is the legitimate alternative to hand-copying browser cookies from a real user session:
    the state is captured by this framework's own login flow, scoped to whatever account the
    framework itself logs in with, and it naturally expires like any other session. It is not a
    mechanism for impersonating a different session or defeating anti-automation checks.

    Disabled by default (`session.reuse_enabled: false` in config/*.yaml) — opt in per environment.
    """

    _state_dir = Path(__file__).parent.parent / ".auth"

    @classmethod
    def _state_path(cls, profile: str) -> Path:
        cls._state_dir.mkdir(parents=True, exist_ok=True)
        safe_profile = "".join(c for c in profile if c.isalnum() or c in ("-", "_")) or "default"
        return cls._state_dir / f"{safe_profile}_state.json"

    @classmethod
    def is_enabled(cls) -> bool:
        return bool(ConfigManager.get("session.reuse_enabled", False))

    @classmethod
    def max_age_seconds(cls) -> int:
        return int(ConfigManager.get("session.max_age_seconds", 6 * 3600))

    @classmethod
    def save_state(cls, context: BrowserContext, profile: str = "default") -> Optional[Path]:
        """Call after a successful login to persist the authenticated context's cookies/storage."""
        path = cls._state_path(profile)
        try:
            context.storage_state(path=str(path))
            logger.info(f"Session state saved for profile '{profile}' at '{path}'")
            return path
        except Exception as e:
            logger.warning(f"Failed to save session state for profile '{profile}': {e}")
            return None

    @classmethod
    def get_fresh_state_path(cls, profile: str = "default") -> Optional[str]:
        """Returns the saved storage_state path if it exists and hasn't exceeded max_age_seconds,
        otherwise None (meaning: no reusable session, fall back to a normal unauthenticated context)."""
        if not cls.is_enabled():
            return None
        path = cls._state_path(profile)
        if not path.exists():
            return None
        age = time.time() - path.stat().st_mtime
        if age > cls.max_age_seconds():
            logger.info(f"Saved session state for profile '{profile}' has expired (age: {int(age)}s)")
            return None

        logger.info(f"Reusing saved session state for profile '{profile}' (age: {int(age)}s)")
        return str(path)

    @classmethod
    def ensure_authenticated(cls, page, page_object: Any = None, strategy_name: str = None, credentials: dict = None) -> bool:
        """
        Delegates authentication execution to AuthStrategyEngine based on active strategy.
        Supports Form, OAuth2, SAML, OTP Gate, and Cookie Storage State authentication.
        """
        from core.auth_strategy_engine import AuthStrategyEngine
        return AuthStrategyEngine.execute_authentication(page, page_object, strategy_name, credentials)

    @classmethod
    def clear_state(cls, profile: str = "default") -> None:
        path = cls._state_path(profile)
        if path.exists():
            try:
                path.unlink()
                logger.info(f"Cleared saved session state for profile '{profile}'.")
            except Exception as e:
                logger.warning(f"Failed to clear session state for profile '{profile}': {e}")
