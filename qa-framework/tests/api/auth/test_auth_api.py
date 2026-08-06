import pytest
from api.api_client import ApiClient
from api.payload_builder import PayloadBuilder
from api.validators import ApiValidator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from api.auth_manager import AuthManager

logger = LoggerManager.get_logger("test_auth_api")

@pytest.mark.api
def test_auth_api_v1_auth_login_success(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_SUCCESS...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    payload = {"email": ConfigManager.get_credential("bookmyshow_email", "dummy_user@webook.com"), "password": ConfigManager.get_credential("bookmyshow_password", "DummyPassword123")}  # valid_auth payload
    response = client.post("/api/v1/auth/login", headers=headers, data=payload)
    validator.validate_status_code(response, 200)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_SUCCESS Passed.")

@pytest.mark.api
def test_auth_api_v1_auth_login_bad_request(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_BAD_REQUEST...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    payload = {"email": "not-an-email", "password": ""}  # invalid_auth payload
    response = client.post("/api/v1/auth/login", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_BAD_REQUEST Passed.")

@pytest.mark.api
def test_auth_api_v1_auth_login_empty_body(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_EMPTY_BODY...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    payload = {}  # empty payload
    response = client.post("/api/v1/auth/login", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_EMPTY_BODY Passed.")

@pytest.mark.api
def test_auth_api_v1_auth_login_payload_tampering(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_PAYLOAD_TAMPERING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    headers["X-Test-Scenario"] = "payload_tampering"
    payload = {"email": ConfigManager.get_credential("bookmyshow_email", "dummy_user@webook.com"), "password": ConfigManager.get_credential("bookmyshow_password", "DummyPassword123")}  # valid_auth payload
    response = client.post("/api/v1/auth/login", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_PAYLOAD_TAMPERING Passed.")

@pytest.mark.api
def test_auth_api_v1_auth_login_replay_attack(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_REPLAY_ATTACK...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    headers["X-Test-Scenario"] = "replay_attack"
    payload = {"email": ConfigManager.get_credential("bookmyshow_email", "dummy_user@webook.com"), "password": ConfigManager.get_credential("bookmyshow_password", "DummyPassword123")}  # valid_auth payload
    response = client.post("/api/v1/auth/login", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_REPLAY_ATTACK Passed.")

@pytest.mark.api
def test_auth_api_v1_auth_login_rate_limiting(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_RATE_LIMITING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    headers["X-Test-Scenario"] = "rate_limiting"
    response = client.post("/api/v1/auth/login", headers=headers)
    validator.validate_status_code(response, 429)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_RATE_LIMITING Passed.")

@pytest.mark.api
def test_auth_api_v1_auth_login_method_not_allowed(api_context):
    logger.info("Running TC_API_AUTH_API_V1_AUTH_LOGIN_METHOD_NOT_ALLOWED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    payload = {}
    response = client.patch("/api/v1/auth/login", headers=headers, data=payload)
    validator.validate_status_code(response, 405)
    logger.info("TC_API_AUTH_API_V1_AUTH_LOGIN_METHOD_NOT_ALLOWED Passed.")
