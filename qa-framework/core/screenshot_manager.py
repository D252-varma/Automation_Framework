import datetime
from pathlib import Path
from playwright.sync_api import Page
import allure
from allure_commons.types import AttachmentType
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("screenshot_manager")

class ScreenshotManager:
    """Handles taking screenshots on failure or demand and attaching them to Allure reports."""

    @staticmethod
    def capture_screenshot(page: Page, name_prefix: str, action_type: str = "", stage: str = "", locator: str = "", strategy: str = "") -> Path:
        """Captures a screenshot of the active browser page and saves it to artifacts."""
        try:
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{name_prefix}_{timestamp}.png"
            dest_dir = Path("artifacts/screenshots")
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest_path = dest_dir / filename
            
            logger.info(f"Capturing screenshot to '{dest_path}'")
            page.screenshot(path=str(dest_path))
            
            # Prepare metadata for Allure
            attachment_name = f"Screenshot: {name_prefix}"
            if action_type:
                attachment_name += f" | Action: {action_type}"
            if stage:
                attachment_name += f" | Stage: {stage}"
            if strategy:
                attachment_name += f" | Strategy: {strategy}"
            
            # Attach to Allure
            allure.attach.file(
                str(dest_path),
                name=attachment_name,
                attachment_type=AttachmentType.PNG
            )
            
            # Optionally attach locator as separate text if present
            if locator:
                allure.attach(
                    locator,
                    name=f"Locator details for {name_prefix}",
                    attachment_type=AttachmentType.TEXT
                )
                
            return dest_path
        except Exception as e:
            logger.error(f"Failed to capture screenshot for '{name_prefix}': {e}", exc_info=True)
            raise
