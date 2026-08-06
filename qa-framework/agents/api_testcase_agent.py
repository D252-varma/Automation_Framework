import os
import json
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiTestCaseAgent(BaseAgent):
    """
    API Test Case Generator.
    Analyzes API requirements and generates api_test_cases.md and api_test_data.json.
    """

    def __init__(self):
        super().__init__("API Test Case Generator", constitutions=[])

    def execute(self, approved_reqs: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generates API test cases in markdown and JSON format.
        """
        system_instruction = self.get_system_prompt(
            "You are the API Test Case Generator. Your job is to output a JSON object containing two fields:\n"
            "1. 'markdown_output': A markdown document listing test cases categorized by Positive, Negative, Boundary, Auth, Security, Schema, Contract, Rate Limiting, Replay, Tampering, Concurrency, Token Expiration, and Refresh.\n"
            "2. 'json_output': A JSON array of these test cases where each element represents a test case including: id, category, method, endpoint, payload_key (optional), expected_status, validation_keys (optional), schema_name (optional).\n\n"
            "Ensure the test cases cover comprehensive, enterprise-level scenarios including contract validation, replay attacks, payload tampering, rate limiting, token expiration, concurrency, and idempotency."
        )

        reqs_text = approved_reqs.get("requirements_markdown", "")
        prompt = (
            "Analyze the following API requirements and generate a comprehensive set of test cases.\n"
            "Include positive tests, negative tests, boundary value checks, auth tests (missing, expired, invalid tokens), "
            "security/threat tests (replay attacks, payload tampering, rate limiting), concurrency/idempotency tests, and contract/schema validation.\n\n"
            f"Requirements:\n{reqs_text}\n\n"
            "Output ONLY the JSON object with keys 'markdown_output' and 'json_output'."
        )

        # 1. Run offline generation first as default
        from pathlib import Path
        from utilities.offline_api_generator import OfflineApiGenerator
        workspace_dir = Path(__file__).parent.parent.parent
        
        offline_success = False
        fallback_markdown = ""
        fallback_json = []
        try:
            discovered_endpoints = OfflineApiGenerator.discover_and_parse(workspace_dir, reqs_text)
            tc_data = OfflineApiGenerator.generate_test_cases(discovered_endpoints)
            fallback_markdown = tc_data.get("markdown_output", "")
            fallback_json = tc_data.get("json_output", [])
            if fallback_markdown and isinstance(fallback_json, list) and len(fallback_json) > 0:
                offline_success = True
                print(f"[ApiTestCaseAgent] Successfully generated {len(fallback_json)} API test cases offline (default).")
        except Exception as e:
            print(f"[ApiTestCaseAgent] Offline API generation failed: {e}")

        # 2. Fallback to Gemini if offline failed or produced nothing
        if not offline_success and os.environ.get("GEMINI_API_KEY"):
            print("[ApiTestCaseAgent] Falling back to Gemini LLM for API test case generation...")
            try:
                import re
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    clean_response = re.sub(r"^```json\s*", "", response, flags=re.IGNORECASE | re.MULTILINE)
                    clean_response = re.sub(r"^```\s*", "", clean_response, flags=re.IGNORECASE | re.MULTILINE)
                    clean_response = clean_response.strip()

                    json_match = re.search(r"({[\s\S]*})", clean_response)
                    if json_match:
                        data = json.loads(json_match.group(1))
                        return {
                            "markdown_output": data.get("markdown_output", ""),
                            "json_output": data.get("json_output", [])
                        }
            except Exception as e:
                print(f"Error calling Gemini or parsing response in ApiTestCaseAgent: {e}")

        return {
            "markdown_output": fallback_markdown,
            "json_output": fallback_json
        }
