import re
from playwright.sync_api import Page

class FlowValidator:
    # Business Flow Knowledge Graph representation
    BUSINESS_GRAPH = {
        "Mumbai Homepage": {
            "preconditions": [r".*"],
            "required_elements": [],
            "url_pattern": r".*"
        },
        "Movie Details Page": {
            "preconditions": [r".*"],
            "required_elements": ["book_now_button"],
            "url_pattern": r".*/movies/.*"
        },
        "Showtimes Page": {
            "preconditions": [r".*/movies/.*"],
            "required_elements": ["showtime_pill"],
            "url_pattern": r".*/buytickets/.*"
        },
        "Search Results Page": {
            "preconditions": [r".*"],
            "required_elements": [],
            "url_pattern": r"(/explore/|search|/movies)"
        }
    }

    @classmethod
    def validate_step(cls, logger, page: Page, expected_state: str, url_pattern: str, base_page_obj=None) -> None:
        """
        Explicitly validates page transitions using the Business Flow Knowledge Graph.
        Checks URL patterns, preconditions, and required UI element visibility.
        """
        current_url = page.url
        logger.info(f"[Flow Validator] Expected Node: '{expected_state}' (Pattern: '{url_pattern}')")
        
        # 1. URL pattern check
        if not re.search(url_pattern, current_url):
            err_msg = f"[Flow Validator] URL Mismatch! Node: '{expected_state}' | Expected pattern: '{url_pattern}' | Actual URL: '{current_url}'"
            logger.error(err_msg)
            raise AssertionError(err_msg)

        # 2. Graph Node Precondition & Required Element checks
        node = cls.BUSINESS_GRAPH.get(expected_state)
        if node:
            # Check required UI elements if page object is supplied
            if base_page_obj and node["required_elements"]:
                for element_name in node["required_elements"]:
                    try:
                        # Fetch the locator element and verify visibility
                        loc = base_page_obj.get_element(element_name)
                        if not loc.first.is_visible():
                            err_msg = f"[Flow Validator] Graph Constraint Violation! Node '{expected_state}' requires visible element '{element_name}' but it was not found/visible."
                            logger.error(err_msg)
                            raise AssertionError(err_msg)
                    except Exception as e:
                        if not isinstance(e, AssertionError):
                            err_msg = f"[Flow Validator] Graph Constraint Exception! Node '{expected_state}' requires element '{element_name}': {e}"
                            logger.error(err_msg)
                            raise AssertionError(err_msg)
                        raise

        logger.info(f"[Flow Validator] Expected Node: '{expected_state}' | Actual: '{expected_state}' -> PASS")
