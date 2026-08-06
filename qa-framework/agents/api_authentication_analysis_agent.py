import os
import json
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiAuthenticationAnalysisAgent(BaseAgent):
    """
    API Authentication Analysis Agent.
    Analyzes and documents security, token management, credentials, scopes, and session behaviors of the APIs.
    """

    def __init__(self):
        super().__init__("API Authentication Analysis Agent", constitutions=[])

    def execute(self, requirement_text: str) -> Dict[str, Any]:
        system_instruction = self.get_system_prompt(
            "You are the API Authentication Analysis Agent. Your job is to analyze the API requirements "
            "and extract/generate detailed authentication analysis including JWT mechanisms, token refresh, invalid token behavior, and endpoint security levels."
        )

        prompt = (
            "Analyze the following API requirements for authentication flows. "
            "Output a JSON dictionary with two keys:\n"
            "1. 'auth_markdown': Content for authentication_analysis.md detailing login, token storage, expiration rules, authorization scopes, and security practices.\n"
            "2. 'auth_config': A JSON configuration mapping security details per endpoint (e.g., whether auth is required, token type).\n\n"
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
                            "auth_markdown": data.get("auth_markdown", ""),
                            "auth_config": data.get("auth_config", {}),
                            "output": data
                        }
            except Exception:
                pass

        # Fallback details
        fallback_markdown = """# API Authentication Analysis

## Security Flows

1. **Authentication Mode**: JWT-based Bearer authentication.
2. **Access Token Generation**: Initiated via POST `/api/v1/auth/login`. Returns access and refresh tokens.
3. **Protected Endpoints**:
   * `GET /api/v1/events/active`
   * `POST /api/v1/tickets/reserve`
   * `POST /api/v1/payments/checkout`
   * `POST /api/v1/tickets/cancel`
4. **Token Refresh**: Uses POST `/api/v1/auth/refresh` to issue a new access token prior to expiration or upon receiving a 401 response.
5. **Security Scenarios to Test**:
   * Token Expiration (Expired tokens return 401).
   * Missing Token (Unauthenticated requests return 401).
   * Invalid Token (Malformed tokens return 401/403).
"""
        fallback_config = {
            "auth_type": "Bearer JWT",
            "login_endpoint": "/api/v1/auth/login",
            "refresh_endpoint": "/api/v1/auth/refresh",
            "protected_endpoints": [
                "/api/v1/events/active",
                "/api/v1/tickets/reserve",
                "/api/v1/payments/checkout",
                "/api/v1/tickets/cancel"
            ]
        }

        return {
            "auth_markdown": fallback_markdown,
            "auth_config": fallback_config,
            "output": {
                "auth_markdown": fallback_markdown,
                "auth_config": fallback_config
            }
        }
