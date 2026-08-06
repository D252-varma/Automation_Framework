import pytest
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from pages.base_page import BasePage

logger = LoggerManager.get_logger("test_verify")

class Homepage(BasePage):
    """Temporary Page class matching homepage.json for testing locator resolution."""
    pass

@pytest.mark.smoke
@pytest.mark.ui
def test_framework_bootstrap(page):
    """Verifies config loading, logging, and BasePage element mapping/resolution."""
    logger.info("Starting framework validation test case...")
    
    # 1. Verify Configuration Manager works
    env = ConfigManager.get("environment")
    base_url = ConfigManager.get("base_url")
    timeout = ConfigManager.get("timeout")
    logger.info(f"Loaded config: environment={env}, base_url={base_url}, timeout={timeout}")
    
    assert env in ["qa", "uat", "prod"], f"Invalid environment loaded: {env}"
    assert base_url is not None, "Base URL is not configured"
    assert timeout > 0, "Timeout must be greater than 0"
    
    # 2. Verify BasePage dynamic locator repository loading
    test_page = Homepage(page)
    assert "search_box" in test_page.locators, "Failed to load 'search_box' locator from homepage.json"
    assert "city_selector" in test_page.locators, "Failed to load 'city_selector' locator from homepage.json"
    
    # 3. Verify locator parsing and construction
    search_input_loc = test_page.get_element("search_box")
    city_selector_loc = test_page.get_element("city_selector")
    
    assert search_input_loc is not None, "Parsed search input locator is None"
    assert city_selector_loc is not None, "Parsed city selector locator is None"
    
    # 4. Verify YAML and Excel loaders (Phase 7)
    from utilities.data_loader import DataLoader
    yaml_data = DataLoader.load_yaml("yaml/login_users.yaml")
    excel_data = DataLoader.load_excel("excel/login_users.xlsx")
    
    assert "users" in yaml_data, "Failed to load 'users' from yaml data"
    assert len(excel_data) > 0, "Excel data loaded is empty"
    # Gap 11 (pain-point.md): this used to cross-check excel_data[0]["username"] against
    # ConfigManager.get_site_credential("primary_email") — but that credential resolver always
    # synthesizes a safe mock default (e.g. "test_qa_user@example.com") when no real credential is
    # configured (see ConfigManager.get_credential's PLACEHOLDER-fallback logic), which is a
    # completely independent value from this fixture file's own sample login data. The two were
    # never meant to be equal, so the comparison failed on every fresh checkout with no real
    # credentials configured — i.e. always, for anyone just validating the framework itself. This
    # loader check only needs to confirm the Excel data itself loaded correctly.
    assert excel_data[0].get("username"), "Excel data missing a 'username' field in its first row"
    
    logger.info("Framework bootstrap verification passed successfully.")
