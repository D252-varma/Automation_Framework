import os
import json
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiDocumentationAgent(BaseAgent):
    """
    API Documentation Agent.
    Generates comprehensive API test documentation detailing endpoints, authentication, constraints, and test suite overview.
    """

    def __init__(self):
        super().__init__("API Documentation Agent", constitutions=[])

    def execute(self, requirement_text: str, endpoint_discovery: str, req_resp_analysis: str, auth_analysis: str) -> Dict[str, Any]:
        system_instruction = self.get_system_prompt(
            "You are the API Documentation Agent. Your job is to compile, organize, and format all API testing artifacts "
            "into a single, comprehensive API testing documentation guide (api_documentation.md)."
        )

        prompt = (
            "You are provided with several individual API analysis outputs:\n\n"
            f"1. Requirements:\n{requirement_text}\n\n"
            f"2. Endpoint Discovery:\n{endpoint_discovery}\n\n"
            f"3. Request/Response Analysis:\n{req_resp_analysis}\n\n"
            f"4. Authentication Analysis:\n{auth_analysis}\n\n"
            "Generate a comprehensive markdown document named api_documentation.md that acts as the developer and QA reference guide. "
            "Output a JSON dictionary with one key: 'documentation_markdown'."
        )

        if os.environ.get("GEMINI_API_KEY"):
            try:
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    json_match = re.search(r"({[\s\S]*})", response)
                    if json_match:
                        data = json.loads(json_match.group(1))
                        return {
                            "documentation_markdown": data.get("documentation_markdown", ""),
                            "output": data
                        }
            except Exception:
                pass

        # Fallback details
        fallback_markdown = f"""# API Testing Documentation Reference Guide

This document acts as the comprehensive reference guide for API automation tests.

---

## 1. Executive Summary
This guide synthesizes API requirements, endpoint discovery, request/response constraints, and auth mechanisms for the Ticket Reservation API.

---

## 2. Endpoint Catalog & Details
{endpoint_discovery}

---

## 3. Request/Response Contracts & Validation
{req_resp_analysis}

---

## 4. Authentication and Security Protocols
{auth_analysis}
"""
        return {
            "documentation_markdown": fallback_markdown,
            "output": {
                "documentation_markdown": fallback_markdown
            }
        }
