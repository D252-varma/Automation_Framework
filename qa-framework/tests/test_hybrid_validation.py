import pytest
from api.api_client import ApiClient
from api.payload_builder import PayloadBuilder
from api.validators import ApiValidator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from urllib.parse import urlparse

logger = LoggerManager.get_logger("test_hybrid_validation")

@pytest.mark.ui
@pytest.mark.api
def test_hybrid_api_to_ui_session_bypass(page, api_context):
    """
    Hybrid Validation:
    1. Authenticates via Mock API to fetch an access token.
    2. Injects this token as a cookie into the live domain's context.
    3. Navigates to the live homepage and verifies the cookie injection succeeded.
    """
    logger.info("Starting Hybrid API-to-UI Validation...")
    
    # 1. API Stage: Log in and retrieve tokens
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    payload = PayloadBuilder.build_login_payload()
    response = client.post("/api/v1/auth/login", data=payload)
    validator.validate_status_code(response, 200)
    
    tokens = response.json()
    access_token = tokens["access_token"]
    
    # 2. UI Bridge Stage: Inject the token directly into the browser context storage
    context = page.context
    
    base_url = ConfigManager.get("base_url", "https://example.com").rstrip("/")
    parsed_base = urlparse(base_url)
    domain = parsed_base.hostname or "example.com"

    # Inject the mock cookie into the browser context
    context.add_cookies([{
        "name": "auth_token",
        "value": access_token,
        "domain": domain,
        "path": "/"
    }])
    
    # 3. UI Verification Stage: Navigate to homepage and check cookie presence in browser
    logger.info(f"Navigating to target homepage to verify injected session cookie: {base_url}")
    page.goto(base_url)
    
    # Fetch cookies from the browser context to verify the bridge injected it correctly
    browser_cookies = context.cookies(base_url)
    cookie_names = [c["name"] for c in browser_cookies]
    
    assert "auth_token" in cookie_names, "Hybrid Bridge Error: Injected auth_token cookie was not found in the browser context!"
    logger.info("Hybrid Session Bypass Validation: Cookie successfully injected and verified in the browser context.")
