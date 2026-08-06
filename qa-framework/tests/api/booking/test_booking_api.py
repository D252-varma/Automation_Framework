import pytest
from api.api_client import ApiClient
from api.payload_builder import PayloadBuilder
from api.validators import ApiValidator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from api.auth_manager import AuthManager

logger = LoggerManager.get_logger("test_booking_api")

@pytest.mark.api
def test_booking_api_v1_booking_success(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_SUCCESS...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {"lockId": "MOCK-LOCKID-001"}  # valid_booking payload
    response = client.post("/api/v1/booking", headers=headers, data=payload)
    validator.validate_status_code(response, 201)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_SUCCESS Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_bad_request(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_BAD_REQUEST...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {"lockId": ""}  # invalid_booking payload
    response = client.post("/api/v1/booking", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_BAD_REQUEST Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_empty_body(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_EMPTY_BODY...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {}  # empty payload
    response = client.post("/api/v1/booking", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_EMPTY_BODY Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_unauthorized(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_UNAUTHORIZED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    response = client.post("/api/v1/booking", headers=headers)
    validator.validate_status_code(response, 401)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_UNAUTHORIZED Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_forbidden(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_FORBIDDEN...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {"Authorization": "Bearer mock_forbidden_token"}
    response = client.post("/api/v1/booking", headers=headers)
    validator.validate_status_code(response, 403)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_FORBIDDEN Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_payload_tampering(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_PAYLOAD_TAMPERING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "payload_tampering"
    payload = {"lockId": "MOCK-LOCKID-001"}  # valid_booking payload
    response = client.post("/api/v1/booking", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_PAYLOAD_TAMPERING Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_replay_attack(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_REPLAY_ATTACK...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "replay_attack"
    payload = {"lockId": "MOCK-LOCKID-001"}  # valid_booking payload
    response = client.post("/api/v1/booking", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_REPLAY_ATTACK Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_rate_limiting(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_RATE_LIMITING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "rate_limiting"
    response = client.post("/api/v1/booking", headers=headers)
    validator.validate_status_code(response, 429)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_RATE_LIMITING Passed.")

@pytest.mark.api
def test_booking_api_v1_booking_method_not_allowed(api_context):
    logger.info("Running TC_API_BOOKING_API_V1_BOOKING_METHOD_NOT_ALLOWED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {}
    response = client.patch("/api/v1/booking", headers=headers, data=payload)
    validator.validate_status_code(response, 405)
    logger.info("TC_API_BOOKING_API_V1_BOOKING_METHOD_NOT_ALLOWED Passed.")
