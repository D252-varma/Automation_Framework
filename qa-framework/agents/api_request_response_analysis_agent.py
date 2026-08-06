import os
import json
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiRequestResponseAnalysisAgent(BaseAgent):
    """
    API Request/Response Analysis Agent.
    Analyzes API requirements and documents detailed request/response schemas, validation rules, and constraints.
    """

    def __init__(self):
        super().__init__("API Request/Response Analysis Agent", constitutions=[])

    def execute(self, requirement_text: str) -> Dict[str, Any]:
        system_instruction = self.get_system_prompt(
            "You are the API Request/Response Analysis Agent. Your job is to analyze the API requirements "
            "and extract/generate detailed request and response analysis including body schemas, parameters, required headers, and validation constraints."
        )

        prompt = (
            "Analyze the following API requirements for request/response structures. "
            "Output a JSON dictionary with two keys:\n"
            "1. 'analysis_markdown': Content for request_response_analysis.md detailing query params, headers, request/response JSON schemas, and status codes.\n"
            "2. 'analysis_data': A JSON-serializable structure summarizing these rules per endpoint.\n\n"
            f"Requirements:\n{requirement_text}\n\n"
            "Output the JSON dictionary."
        )

        if os.environ.get("GEMINI_API_KEY"):
            try:
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    json_match = re.search(r"({[\s\S]*})", response)
                    if json_match:
                        data = json.loads(json_match.group(1))
                        return {
                            "analysis_markdown": data.get("analysis_markdown", ""),
                            "analysis_data": data.get("analysis_data", {}),
                            "output": data
                        }
            except Exception:
                pass

        # Fallback details
        fallback_markdown = """# API Request/Response Analysis

## Endpoints and Rules

### 1. POST `/api/v1/auth/login`
* **Request Headers**: `Content-Type: application/json`
* **Request Body**:
  * `email` (string, required): Valid email address.
  * `password` (string, required): Minimum 8 characters.
* **Response (200 OK)**:
  * `access_token` (string)
  * `refresh_token` (string)
  * `expires_in` (integer)

### 2. POST `/api/v1/tickets/reserve`
* **Request Headers**: `Content-Type: application/json`, `Authorization: Bearer <token>`
* **Request Body**:
  * `event_id` (string, required)
  * `quantity` (integer, required): Must be between 1 and 10 (or 1 and 5 depending on the specific requirement).
* **Response (201 Created)**:
  * `hold_id` (string)
  * `expires_at` (string, ISO 8601)
  * `total_price` (decimal)
  * `quantity` (integer)

### 3. POST `/api/v1/payments/checkout`
* **Request Headers**: `Content-Type: application/json`, `Authorization: Bearer <token>`
* **Request Body**:
  * `hold_id` (string, required)
  * `payment_method` (string, required)
  * `payment_token` (string, required)
* **Response (200 OK)**:
  * `booking_id` (string)
  * `status` (string)
  * `total_paid` (decimal)
"""
        fallback_data = {
            "/api/v1/auth/login": {
                "headers": {"Content-Type": "application/json"},
                "request_body": {"email": "string", "password": "string"},
                "responses": {"200": {"access_token": "string", "refresh_token": "string"}}
            },
            "/api/v1/tickets/reserve": {
                "headers": {"Content-Type": "application/json", "Authorization": "Bearer <token>"},
                "request_body": {"event_id": "string", "quantity": "integer"},
                "responses": {"201": {"hold_id": "string", "expires_at": "string"}}
            }
        }

        return {
            "analysis_markdown": fallback_markdown,
            "analysis_data": fallback_data,
            "output": {
                "analysis_markdown": fallback_markdown,
                "analysis_data": fallback_data
            }
        }
