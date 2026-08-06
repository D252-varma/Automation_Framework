from pages.base_page import BasePage

class MakemytripWebAutomationGeneratedPage(BasePage):
    """Generated POM definition for Makemytrip_Web_Automation."""

    def navigate(self) -> None:
        """Navigates directly to the page using base url and path."""
        super().navigate("/")

    def click__metadata(self) -> None:
        """Clicks the _metadata control."""
        self.click("_metadata")

    def perform_action_on__metadata(self, *args, **kwargs) -> None:
        """Semantic action dispatcher alias for _metadata."""
        if args and (false or "fill" in "_metadata"):
            self.fill("_metadata", str(args[0]))
        else:
            self.click("_metadata")

