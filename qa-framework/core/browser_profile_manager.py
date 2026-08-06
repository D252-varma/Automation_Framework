import shutil
from pathlib import Path

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("browser_profile_manager")


class BrowserProfileManager:
    """
    Owns the COMPLETE, per-website persistent browser profile (cookies, localStorage,
    IndexedDB, disk cache, service worker state, etc.) that Stage 2's fallback workflow
    captures via `launch_persistent_context`'s `user_data_dir`.

    This replaces the old cookie-only SessionManager-based fallback: instead of restoring a
    `storage_state` snapshot into a fresh context, later runs reopen the exact same profile
    directory and behave as the same returning browser. One profile directory per site name,
    so the framework always knows which profile belongs to which website and different sites
    never collide.

    Deliberately does NOT run an automated "is this still valid" navigation check before trusting
    a stored profile: an automated re-visit is itself a bot signal regardless of which real
    cookies/profile it replays, so that check was tripping the exact same anti-bot challenge it
    was trying to detect and then discarding a perfectly good, manually-captured profile as a
    false negative. A profile is trusted until something using it for real (e.g. exploration,
    execution) actually fails — see EnvironmentFallbackManager for where that leads to a
    deliberate BrowserProfileManager.invalidate() + re-capture.
    """

    _profiles_dir = Path(__file__).parent.parent / ".browser_profiles"

    @classmethod
    def profile_dir(cls, site_name: str) -> Path:
        cls._profiles_dir.mkdir(parents=True, exist_ok=True)
        safe_site = "".join(c for c in site_name if c.isalnum() or c in ("-", "_")) or "default"
        return cls._profiles_dir / safe_site

    @classmethod
    def has_profile(cls, site_name: str) -> bool:
        """A persistent context creates its user_data_dir the instant it launches, so an empty
        directory means capture never actually completed — only a non-empty one counts."""
        directory = cls.profile_dir(site_name)
        return directory.exists() and any(directory.iterdir())

    @classmethod
    def invalidate(cls, site_name: str) -> None:
        """Discards the stored profile so the next fallback run captures a fresh one."""
        directory = cls.profile_dir(site_name)
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
            logger.info(f"[BrowserProfileManager] Cleared stored browser profile for '{site_name}'.")
