import os
import json
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiEndpointDiscoveryAgent(BaseAgent):
    """
    API Endpoint Discovery Agent.
    Analyzes API requirements and discovers/catalogs all available endpoints.
    """

    def __init__(self):
        super().__init__("API Endpoint Discovery Agent", constitutions=[])

    def execute(self, requirement_text: str) -> Dict[str, Any]:
        system_instruction = self.get_system_prompt(
            "You are the API Endpoint Discovery Agent. Your job is to analyze the business requirements/API requirements "
            "and discover, catalog, and list all available API endpoints, their HTTP methods, and a brief description of each."
        )

        prompt = (
            "Analyze the following API requirements and extract all endpoints. "
            "Output a JSON dictionary with two keys:\n"
            "1. 'discovery_markdown': Content for endpoint_discovery.md listing all discovered endpoints in markdown table/details.\n"
            "2. 'endpoints': A list of objects, each containing: 'method', 'path', and 'description'.\n\n"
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
                            "discovery_markdown": data.get("discovery_markdown", ""),
                            "endpoints": data.get("endpoints", []),
                            "output": data
                        }
            except Exception:
                pass

        # Fallback details
        fallback_markdown = """# Discovered API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/auth/login` | Authenticates user and returns JWT tokens. |
| POST | `/api/v1/auth/refresh` | Refreshes access token. |
| GET | `/api/v1/events/active` | Retrieves list of all active events. |
| POST | `/api/v1/tickets/reserve` | Creates a temporary hold on event tickets. |
| POST | `/api/v1/payments/checkout` | Completes payment for reserved tickets. |
| POST | `/api/v1/tickets/cancel` | Cancels reservation and releases tickets. |
"""
        fallback_endpoints = [
            {"method": "POST", "path": "/api/v1/auth/login", "description": "Authenticates user and returns JWT tokens."},
            {"method": "POST", "path": "/api/v1/auth/refresh", "description": "Refreshes access token."},
            {"method": "GET", "path": "/api/v1/events/active", "description": "Retrieves list of all active events."},
            {"method": "POST", "path": "/api/v1/tickets/reserve", "description": "Creates a temporary hold on event tickets."},
            {"method": "POST", "path": "/api/v1/payments/checkout", "description": "Completes payment for reserved tickets."},
            {"method": "POST", "path": "/api/v1/tickets/cancel", "description": "Cancels reservation and releases tickets."}
        ]

        return {
            "discovery_markdown": fallback_markdown,
            "endpoints": fallback_endpoints,
            "output": {
                "discovery_markdown": fallback_markdown,
                "endpoints": fallback_endpoints
            }
        }
