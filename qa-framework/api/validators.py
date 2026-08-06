import os
import json
import time
from typing import List, Dict, Any, Union
from playwright.sync_api import APIResponse
from core.logger_manager import LoggerManager

class ApiValidator:
    """
    Validator class for validating Playwright APIResponses.
    Ensures status codes, JSON schema elements, contract fields, and response times match expectations.
    """

    def __init__(self):
        self.logger = LoggerManager.get_logger("api_validator")

    def validate_status_code(self, response: APIResponse, expected_status: int) -> None:
        """Validates that the HTTP status code matches expectations."""
        self.logger.info(f"Validating status code: expected {expected_status}, actual {response.status}")
        assert response.status == expected_status, (
            f"Expected HTTP status {expected_status}, but received: {response.status} ({response.status_text})"
        )

    def validate_response_time(self, response_time_ms: float, max_threshold_ms: float = 2000.0) -> None:
        """Validates response time against a threshold."""
        self.logger.info(f"Validating response time: threshold {max_threshold_ms}ms, actual {response_time_ms:.2f}ms")
        assert response_time_ms <= max_threshold_ms, (
            f"Response time threshold exceeded! Maximum allowed: {max_threshold_ms}ms, actual: {response_time_ms:.2f}ms"
        )

    def validate_value_match(self, actual_value: Any, expected_value: Any, field_name: str) -> None:
        """Validates that a specific field in the response matches the expected value."""
        self.logger.info(f"Validating value match for field '{field_name}': expected '{expected_value}', actual '{actual_value}'")
        assert actual_value == expected_value, (
            f"Value mismatch for '{field_name}'. Expected: '{expected_value}', but got: '{actual_value}'"
        )

    def validate_json_schema(self, response_body: Any, required_keys: List[str]) -> None:
        """Validates that the response contains the list of required top-level keys."""
        self.logger.info("Validating JSON response structure against required schema keys...")
        if isinstance(response_body, list):
            for index, item in enumerate(response_body):
                for key in required_keys:
                    assert key in item, f"Item at index {index} in the response body list is missing key: '{key}'"
        else:
            for key in required_keys:
                assert key in response_body, f"Response body is missing key: '{key}'"

    def validate_contract(self, response_body: Any, schema_name: str) -> None:
        """
        Validates the response body against a predefined contract schema stored in api/schemas/.
        Checks for missing fields, incorrect types, and unexpected fields.
        """
        self.logger.info(f"Validating response contract against schema '{schema_name}'...")
        
        schema_path = os.path.join(os.path.dirname(__file__), "schemas", f"{schema_name}.json")
        if not os.path.exists(schema_path):
            self.logger.warning(f"Contract schema file not found at: {schema_path}. Creating a default schema from body.")
            self._generate_default_schema(response_body, schema_path)
            return

        with open(schema_path, "r", encoding="utf-8") as f:
            schema = json.load(f)

        if isinstance(response_body, list):
            for index, item in enumerate(response_body):
                self._check_item_contract(item, schema, f"list[{index}]")
        else:
            self._check_item_contract(response_body, schema, "body")

    def _check_item_contract(self, item: Dict[str, Any], schema: Dict[str, Any], path: str) -> None:
        """Recursively checks a dictionary item against a schema structure."""
        # 1. Detect missing fields
        for field, rules in schema.items():
            required = rules.get("required", True)
            if required and field not in item:
                raise AssertionError(f"Contract Violation: Missing required field '{field}' at path: {path}")

        # 2. Check types and unexpected fields
        for field, value in item.items():
            if field not in schema:
                raise AssertionError(f"Contract Violation: Unexpected additional field '{field}' found at path: {path}")

            expected_type_str = schema[field].get("type")
            if expected_type_str:
                actual_type_str = type(value).__name__
                # Map float/int to numeric comparisons if needed
                type_mapping = {"str": "str", "int": "int", "float": "float", "bool": "bool", "dict": "dict", "list": "list"}
                mapped_expected = type_mapping.get(expected_type_str, expected_type_str)
                
                # Check for float/int compatibility (numeric)
                is_numeric = (mapped_expected in ["int", "float"] and actual_type_str in ["int", "float"])
                if actual_type_str != mapped_expected and not is_numeric:
                    raise AssertionError(
                        f"Contract Violation: Incorrect data type for field '{field}' at path: {path}. "
                        f"Expected: '{mapped_expected}', Actual: '{actual_type_str}'"
                    )

            # Recursive check for nested dicts
            if isinstance(value, dict) and "properties" in schema[field]:
                self._check_item_contract(value, schema[field]["properties"], f"{path}.{field}")

    def _generate_default_schema(self, response_body: Any, schema_path: str) -> None:
        """Automatically builds and stores a schema schema JSON file based on the response shape."""
        os.makedirs(os.path.dirname(schema_path), exist_ok=True)
        
        sample_item = response_body[0] if isinstance(response_body, list) and len(response_body) > 0 else response_body
        if not isinstance(sample_item, dict):
            return

        schema = {}
        for k, v in sample_item.items():
            schema[k] = {
                "type": type(v).__name__,
                "required": True
            }
            if isinstance(v, dict):
                # Nested dicts
                schema[k]["properties"] = {}
                for nk, nv in v.items():
                    schema[k]["properties"][nk] = {
                        "type": type(nv).__name__,
                        "required": True
                    }

        with open(schema_path, "w", encoding="utf-8") as f:
            json.dump(schema, f, indent=4)
        self.logger.info(f"Auto-generated default contract schema saved to: {schema_path}")
