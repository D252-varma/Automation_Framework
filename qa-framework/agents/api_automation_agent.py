import os
import json
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiAutomationAgent(BaseAgent):
    """
    API Test Script Generator.
    Generates Playwright APIRequestContext scripts organized by feature folders.
    """

    def __init__(self):
        super().__init__("API Test Script Generator", constitutions=[])

    def execute(self, input_data: Any) -> Dict[str, Any]:
        """
        Generates pytest scripts organized by features.
        """
        test_cases = input_data.get("test_cases", [])
        feature = input_data.get("feature", "event_ticket_reservation")

        system_instruction = self.get_system_prompt(
            "You are the API Test Script Generator. Your job is to output a JSON dictionary mapping "
            "pytest python test file paths to their complete file content. The paths should look like:\n"
            "- 'tests/api/auth/test_auth_api.py'\n"
            "- 'tests/api/events/test_events_api.py'\n"
            "- 'tests/api/reservation/test_reservation_api.py'\n"
            "- 'tests/api/payments/test_payments_api.py'\n\n"
            "Use Playwright APIRequestContext via the `api_context` fixture, ApiClient, PayloadBuilder, and ApiValidator."
        )

        prompt = (
            "Generate python pytest test files matching the following JSON test cases. "
            "Organize them in a JSON dictionary matching file paths to file content.\n\n"
            f"Test cases:\n{json.dumps(test_cases, indent=2)}\n\n"
            "Output ONLY the JSON dictionary."
        )

        if os.environ.get("GEMINI_API_KEY"):
            try:
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    # Strip markdown blocks if any
                    clean_response = re.sub(r"^```json\s*", "", response, flags=re.IGNORECASE | re.MULTILINE)
                    clean_response = re.sub(r"^```\s*", "", clean_response, flags=re.IGNORECASE | re.MULTILINE)
                    clean_response = clean_response.strip()
                    
                    json_match = re.search(r"({[\s\S]*})", clean_response)
                    if json_match:
                        data = json.loads(json_match.group(1))
                        return {
                            "status": "success",
                            "output": data
                        }
            except Exception as e:
                print(f"Error calling Gemini or parsing response in ApiAutomationAgent: {e}")

        # Dynamic project-independent offline fallback
        from pathlib import Path
        from utilities.offline_api_generator import OfflineApiGenerator
        workspace_dir = Path(__file__).parent.parent.parent
        fallback_output = OfflineApiGenerator.generate_test_scripts(test_cases, feature)
 
        return {
            "status": "success",
            "output": fallback_output
        }
