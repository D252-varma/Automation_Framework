import pytest
from api.api_client import ApiClient
from api.payload_builder import PayloadBuilder
from api.validators import ApiValidator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from api.auth_manager import AuthManager

logger = LoggerManager.get_logger("test_seat-lock_api")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_success(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_SUCCESS...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {"showId": "MOCK-SHOWID-001", "seatIds": ["A1", "A2"]}  # valid_seat-lock payload
    response = client.post("/api/v1/seat-lock", headers=headers, data=payload)
    validator.validate_status_code(response, 201)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_SUCCESS Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_bad_request(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_BAD_REQUEST...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {"showId": "", "seatIds": ""}  # invalid_seat-lock payload
    response = client.post("/api/v1/seat-lock", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_BAD_REQUEST Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_empty_body(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_EMPTY_BODY...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {}  # empty payload
    response = client.post("/api/v1/seat-lock", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_EMPTY_BODY Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_unauthorized(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_UNAUTHORIZED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    response = client.post("/api/v1/seat-lock", headers=headers)
    validator.validate_status_code(response, 401)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_UNAUTHORIZED Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_forbidden(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_FORBIDDEN...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {"Authorization": "Bearer mock_forbidden_token"}
    response = client.post("/api/v1/seat-lock", headers=headers)
    validator.validate_status_code(response, 403)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_FORBIDDEN Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_payload_tampering(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_PAYLOAD_TAMPERING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "payload_tampering"
    payload = {"showId": "MOCK-SHOWID-001", "seatIds": ["A1", "A2"]}  # valid_seat-lock payload
    response = client.post("/api/v1/seat-lock", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_PAYLOAD_TAMPERING Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_replay_attack(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_REPLAY_ATTACK...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "replay_attack"
    payload = {"showId": "MOCK-SHOWID-001", "seatIds": ["A1", "A2"]}  # valid_seat-lock payload
    response = client.post("/api/v1/seat-lock", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_REPLAY_ATTACK Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_rate_limiting(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_RATE_LIMITING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "rate_limiting"
    response = client.post("/api/v1/seat-lock", headers=headers)
    validator.validate_status_code(response, 429)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_RATE_LIMITING Passed.")

@pytest.mark.api
def test_seat_lock_api_v1_seat_lock_method_not_allowed(api_context):
    logger.info("Running TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_METHOD_NOT_ALLOWED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {}
    response = client.patch("/api/v1/seat-lock", headers=headers, data=payload)
    validator.validate_status_code(response, 405)
    logger.info("TC_API_SEAT-LOCK_API_V1_SEAT_LOCK_METHOD_NOT_ALLOWED Passed.")
