import time
from typing import Optional

from core.browser_manager import BrowserManager
from core.browser_profile_manager import BrowserProfileManager
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("environment_fallback")


class EnvironmentFallbackManager:
    """
    Manages the Fallback Workflow for Environment Validation (Stage 2).

    When sandbox access fails twice, this manager reuses a previously stored, complete
    per-website browser profile if one exists; otherwise it launches a persistent browser for
    manual exploration (the user solves any CAPTCHA themselves), captures the resulting profile,
    and stores it for future runs. The browser profile — not cookies alone — is the primary
    reusable session mechanism, so a returning run behaves like the same browser.

    A stored profile is trusted on sight, with no automated "does this still work" pre-check: an
    automated re-visit is itself a bot signal regardless of which real cookies/profile it
    replays, so probing for validity would trip the exact same anti-bot challenge it's trying to
    detect and throw away a perfectly good, manually-captured profile as a false negative. If a
    profile genuinely goes stale, that surfaces downstream (e.g. a later stage using it hits a
    challenge page) rather than from a synthetic pre-flight check here.
    """

    @classmethod
    def check_existing_profile(cls, site_name: str) -> Optional[str]:
        """Returns the stored profile directory for the site if one exists, otherwise None
        (meaning: manual exploration is required)."""
        if not BrowserProfileManager.has_profile(site_name):
            return None
        profile_dir = str(BrowserProfileManager.profile_dir(site_name))
        logger.info(f"[FallbackManager] Reusing stored browser profile for '{site_name}' at '{profile_dir}'.")
        return profile_dir

    @classmethod
    def launch_persistent_exploration_session(cls, base_url: str, site_name: str) -> Optional[str]:
        """
        Launches a persistent browser context rooted at this site's dedicated profile
        directory, lets the user explore the target website naturally and solve any CAPTCHA
        manually, then waits for confirmation before handing control back. Because the context
        is persistent, everything the user's session touches (cookies, localStorage, IndexedDB,
        disk cache) is written straight to the profile directory as they browse — there is no
        separate "capture" step, closing the context simply finalizes what's already on disk.
        """
        profile_dir = BrowserProfileManager.profile_dir(site_name)
        logger.info(f"[FallbackManager] Launching persistent browser profile for '{base_url}' (site: '{site_name}') at '{profile_dir}'...")

        browser_manager = BrowserManager()
        try:
            context = browser_manager.create_persistent_context(str(profile_dir))
        except Exception as e:
            logger.error(f"[FallbackManager] Error launching persistent browser profile: {e}")
            browser_manager.stop_playwright()
            return None

        try:
            # Deliberately does NOT auto-navigate anywhere: a context that opens and immediately
            # jumps straight to the target URL is itself a bot signal to sites like this one.
            # The browser opens on a blank page and the user types the URL / navigates in
            # themselves, the way a real returning visitor would.
            context.pages[0] if context.pages else context.new_page()

            # Interactive Exploration Loop (Done vs Try Again)
            exploring = True
            while exploring:
                print("\n================================================================================")
                print("[PERSISTENT BROWSER FALLBACK INITIATED]")
                print("Target website was inaccessible from the standard sandbox connection.")
                print("A persistent browser window has been opened — it is blank on purpose.")
                print(f"Please navigate to the target site yourself (e.g. {base_url}) and explore naturally.")
                print("If a CAPTCHA appears, please solve it manually — this framework does not attempt")
                print("to solve CAPTCHA challenges automatically.")
                print("--------------------------------------------------------------------------------")
                print("Options:")
                print("  [1] Done exploring the website")
                print("  [2] Continue exploring")
                print("================================================================================\n")

                try:
                    choice = input("Select option (1 or 2) [default: 1]: ").strip()
                    if choice == "2":
                        print("\n[Fallback] Continuing exploration session. Explore the website further in the persistent browser window...")
                        time.sleep(3)
                    else:
                        exploring = False
                except (EOFError, KeyboardInterrupt):
                    print("\n[FallbackManager] Non-interactive / stream input detected. Concluding exploration...")
                    exploring = False

            logger.info(f"[FallbackManager] Captured complete browser profile for '{site_name}' at '{profile_dir}'")
            return str(profile_dir)
        finally:
            context.close()
            browser_manager.stop_playwright()

    @classmethod
    def execute_fallback_workflow(cls, base_url: str, site_name: str) -> Optional[str]:
        """
        Main Fallback Workflow Entry Point:
        1. If a stored browser profile already exists for this site, reuse it directly — no
           automated validity probe, no manual exploration requested again.
        2. Otherwise, launch the persistent browser for manual exploration, let the user solve
           any CAPTCHA themselves, and capture the site's browser profile from what results.
        Returns the path to the site's browser profile directory to use going forward.

        To force a fresh capture for a site that has genuinely gone stale, call
        BrowserProfileManager.invalidate(site_name) before this (or delete
        .browser_profiles/<site_name>/ directly) — this method itself never discards an
        existing profile.
        """
        print(f"\n[Environment Fallback] Initiating Fallback Workflow for target site: '{site_name}' ({base_url})")

        existing_profile = cls.check_existing_profile(site_name)
        if existing_profile:
            print(f"✓ Found a stored browser profile for '{site_name}'. Skipping manual exploration.")
            return existing_profile

        return cls.launch_persistent_exploration_session(base_url, site_name)
