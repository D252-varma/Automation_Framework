import random
from pathlib import Path
import yaml
from playwright.sync_api import Page, Locator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager


class HumanBehaviorEngine:
    """
    Simulates human-like interaction timing and mouse movement on top of raw Playwright
    actions, driven by the active profile in config/behavior_profiles.yaml (selected via
    human_behavior.profile in qa.yaml/uat.yaml/prod.yaml).

    Every method degrades to an instant, direct Playwright call when human_behavior.enabled
    is false (the default), so existing timing-sensitive flows and CI runs are unaffected
    unless a caller explicitly opts in. Reusable across every website — nothing here is
    specific to any one site.
    """

    _profiles_cache = None

    def __init__(self, page: Page):
        self.page = page
        self.logger = LoggerManager.get_logger("HumanBehaviorEngine")
        self.enabled = ConfigManager.get("human_behavior.enabled", False)
        profile_name = ConfigManager.get("human_behavior.profile", "average")
        self.profile = self._load_profile(profile_name)

    @classmethod
    def _load_profile(cls, name: str) -> dict:
        if cls._profiles_cache is None:
            config_path = Path(__file__).parent.parent / "config" / "behavior_profiles.yaml"
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f) or {}
                cls._profiles_cache = data.get("profiles", {})
            except Exception:
                cls._profiles_cache = {}
        return cls._profiles_cache.get(name) or cls._profiles_cache.get("average", {})

    def _rand_range(self, bounds, default=(50, 150)):
        low, high = bounds if bounds else default
        return random.uniform(low, high)

    def move_to(self, locator: Locator) -> None:
        """Moves the mouse along a short curved path toward the locator's center instead of
        Playwright's default instant jump. No-op if human behavior is disabled or the
        element's bounding box can't be resolved."""
        if not self.enabled:
            return
        try:
            box = locator.bounding_box()
            if not box:
                return
            target_x = box["x"] + box["width"] / 2
            target_y = box["y"] + box["height"] / 2
            steps = max(1, int(self.profile.get("mouse_move_steps", 4)))
            step_delay = self.profile.get("mouse_speed_ms_per_step", 15)

            # Curve through a randomized control point (quadratic-bezier-style arc) rather than
            # a straight line, so repeated movements don't look mechanically identical.
            start_x, start_y = target_x + random.uniform(-80, 80), target_y + random.uniform(-80, 80)
            control_x = (start_x + target_x) / 2 + random.uniform(-40, 40)
            control_y = (start_y + target_y) / 2 + random.uniform(-40, 40)

            for i in range(1, steps + 1):
                t = i / steps
                x = (1 - t) ** 2 * start_x + 2 * (1 - t) * t * control_x + t ** 2 * target_x
                y = (1 - t) ** 2 * start_y + 2 * (1 - t) * t * control_y + t ** 2 * target_y
                self.page.mouse.move(x, y)
                self.page.wait_for_timeout(step_delay)
        except Exception as e:
            self.logger.debug(f"HumanBehaviorEngine.move_to skipped: {e}")

    def human_click(self, locator: Locator) -> None:
        """Moves to the element with a curved path, hesitates briefly, then clicks. Falls back
        to a plain click() when human behavior is disabled."""
        if not self.enabled:
            locator.click()
            return
        self.move_to(locator)
        self.page.wait_for_timeout(self._rand_range(self.profile.get("pre_click_hesitation_ms"), (50, 150)))
        locator.click()

    def human_type(self, locator: Locator, value: str) -> None:
        """Clears the field and types character-by-character with variable delay, occasionally
        mistyping and backspacing a trailing character before continuing (simulated typing
        corrections). Falls back to a plain fill() when human behavior is disabled."""
        if not self.enabled:
            locator.fill(value)
            return

        locator.click()
        locator.fill("")
        delay_bounds = self.profile.get("typing_delay_ms", [60, 140])
        correction_probability = self.profile.get("typing_correction_probability", 0.0)

        for char in value:
            if random.random() < correction_probability:
                wrong_char = random.choice("abcdefghijklmnopqrstuvwxyz")
                locator.type(wrong_char, delay=self._rand_range(delay_bounds))
                self.page.wait_for_timeout(self._rand_range(delay_bounds))
                locator.press("Backspace")
            locator.type(char, delay=self._rand_range(delay_bounds))

    def reading_pause(self) -> None:
        """Small pause simulating a user looking at a freshly-loaded page before acting.
        No-op when human behavior is disabled."""
        if not self.enabled:
            return
        self.page.wait_for_timeout(self._rand_range(self.profile.get("reading_pause_ms"), (200, 500)))
