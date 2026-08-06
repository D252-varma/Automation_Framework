import os
from typing import List, Any
from core.config_manager import ConfigManager
from core.screenshot_manager import ScreenshotManager
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("screenshot_strategy_engine")

class ScreenshotStrategyEngine:
    """Centralized engine to evaluate if a screenshot should be taken based on configuration strategies."""

    @classmethod
    def get_configured_strategies(cls) -> List[str]:
        """Retrieves the list of configured screenshot strategies. Falls back to ['failure'] if not configured."""
        screenshot_config = ConfigManager.get("screenshot")
        
        # If the screenshot config block is entirely missing or disabled, return default
        if not screenshot_config:
            return ["failure"]
            
        if not screenshot_config.get("enabled", True):
            return []
            
        strategy = screenshot_config.get("strategy")
        if strategy is None:
            return ["failure"]
            
        if isinstance(strategy, str):
            return [strategy.lower()]
            
        if isinstance(strategy, list):
            return [s.lower() for s in strategy if isinstance(s, str)]
            
        return ["failure"]

    @classmethod
    def should_take_screenshot(cls, action_type: str, execution_stage: str, test_status: str = "pass") -> bool:
        """
        Evaluates whether a screenshot should be taken based on the configured strategies.
        
        :param action_type: The type of action being performed (e.g., 'click', 'fill', 'navigate', 'assertion')
        :param execution_stage: The stage of the action (e.g., 'before_action', 'after_action', 'failure')
        :param test_status: The overall status ('pass', 'fail')
        :return: True if a screenshot should be captured, False otherwise.
        """
        strategies = cls.get_configured_strategies()
        if not strategies:
            return False
            
        if "everything" in strategies:
            return True
            
        if test_status == "fail" and "failure" in strategies:
            return True
            
        if execution_stage == "before_action" and "before_action" in strategies:
            return True
            
        if execution_stage == "after_action" and "after_action" in strategies:
            return True
            
        if "before_after" in strategies and execution_stage in ["before_action", "after_action"]:
            return True
            
        # Specific action strategies (e.g., 'click_only', 'input_only', 'navigation_only')
        if action_type == "navigate" and "navigation" in strategies:
            # We assume navigation screenshots are taken after the action (page loaded)
            if execution_stage == "after_action":
                return True
                
        if action_type == "click" and "click" in strategies and execution_stage == "after_action":
            return True
            
        if action_type == "fill" and "input" in strategies and execution_stage == "after_action":
            return True
            
        if action_type == "select" and "selection" in strategies and execution_stage == "after_action":
            return True

        if action_type == "assertion" and "assertion" in strategies and execution_stage == "before_action":
            return True
            
        return False

    @classmethod
    def capture(cls, page: Any, action_type: str, execution_stage: str, test_status: str = "pass", name_prefix: str = "", locator: str = "") -> None:
        """
        Evaluates the current state against configured strategies and captures a screenshot if required.
        
        :param page: The Playwright page object.
        :param action_type: Action type (e.g., 'click', 'fill').
        :param execution_stage: Stage (e.g., 'before_action', 'after_action').
        :param test_status: 'pass' or 'fail'.
        :param name_prefix: Custom prefix for the screenshot file.
        :param locator: Locator string for metadata context.
        """
        if cls.should_take_screenshot(action_type, execution_stage, test_status):
            if not name_prefix:
                name_prefix = f"{action_type}_{execution_stage}"
                
            try:
                # Capture and attach metadata
                # We will pass the strategy that triggered it, action type, and locator to the ScreenshotManager
                trigger_strategy = execution_stage if test_status == "pass" else "failure"

                dest_path = ScreenshotManager.capture_screenshot(
                    page,
                    name_prefix,
                    action_type=action_type,
                    stage=execution_stage,
                    locator=locator,
                    strategy=trigger_strategy
                )

                # Screenshot Lifecycle Management: register this file so a passing test can
                # clean it up afterward (see conftest.py's browser_context teardown). Only
                # failure-triggered captures are meant to survive a passing run, but those
                # only exist on a failing test anyway, so unconditional tracking here is safe.
                screenshot_log = getattr(page.context, "screenshot_log", None)
                if screenshot_log is not None:
                    screenshot_log.append(dest_path)
            except Exception as e:
                logger.error(f"ScreenshotStrategyEngine failed to capture screenshot: {e}", exc_info=True)
