import pytest
from api.api_client import ApiClient
from api.payload_builder import PayloadBuilder
from api.validators import ApiValidator
from core.config_manager import ConfigManager
from core.logger_manager import LoggerManager
from api.auth_manager import AuthManager

logger = LoggerManager.get_logger("test_payment_api")

@pytest.mark.api
def test_payment_api_v1_payment_success(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_SUCCESS...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {"bookingId": "MOCK-BOOKINGID-001", "paymentMethod": "Visa", "amount": 150.0}  # valid_payment payload
    response = client.post("/api/v1/payment", headers=headers, data=payload)
    validator.validate_status_code(response, 200)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_SUCCESS Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_bad_request(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_BAD_REQUEST...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {"bookingId": "", "paymentMethod": "", "amount": -1}  # invalid_payment payload
    response = client.post("/api/v1/payment", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_BAD_REQUEST Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_empty_body(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_EMPTY_BODY...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {}  # empty payload
    response = client.post("/api/v1/payment", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_EMPTY_BODY Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_unauthorized(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_UNAUTHORIZED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {}
    response = client.post("/api/v1/payment", headers=headers)
    validator.validate_status_code(response, 401)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_UNAUTHORIZED Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_forbidden(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_FORBIDDEN...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = {"Authorization": "Bearer mock_forbidden_token"}
    response = client.post("/api/v1/payment", headers=headers)
    validator.validate_status_code(response, 403)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_FORBIDDEN Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_payload_tampering(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_PAYLOAD_TAMPERING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "payload_tampering"
    payload = {"bookingId": "MOCK-BOOKINGID-001", "paymentMethod": "Visa", "amount": 150.0}  # valid_payment payload
    response = client.post("/api/v1/payment", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_PAYLOAD_TAMPERING Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_replay_attack(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_REPLAY_ATTACK...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "replay_attack"
    payload = {"bookingId": "MOCK-BOOKINGID-001", "paymentMethod": "Visa", "amount": 150.0}  # valid_payment payload
    response = client.post("/api/v1/payment", headers=headers, data=payload)
    validator.validate_status_code(response, 400)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_REPLAY_ATTACK Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_rate_limiting(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_RATE_LIMITING...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    headers["X-Test-Scenario"] = "rate_limiting"
    response = client.post("/api/v1/payment", headers=headers)
    validator.validate_status_code(response, 429)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_RATE_LIMITING Passed.")

@pytest.mark.api
def test_payment_api_v1_payment_method_not_allowed(api_context):
    logger.info("Running TC_API_PAYMENT_API_V1_PAYMENT_METHOD_NOT_ALLOWED...")
    client = ApiClient(api_context)
    validator = ApiValidator()
    
    headers = AuthManager.get_auth_headers()
    payload = {}
    response = client.patch("/api/v1/payment", headers=headers, data=payload)
    validator.validate_status_code(response, 405)
    logger.info("TC_API_PAYMENT_API_V1_PAYMENT_METHOD_NOT_ALLOWED Passed.")
