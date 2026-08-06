import os
import json
import re
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiPayloadGeneratorAgent(BaseAgent):
    """
    API Payload and Schema Generator Agent.
    Dynamically generates JSON Schemas and python payload builders based on requirements.
    """

    def __init__(self):
        super().__init__("API Payload and Schema Generator Agent", constitutions=[])

    def execute(self, requirement_text: str) -> Dict[str, Any]:
        system_instruction = self.get_system_prompt(
            "You are the API Payload and Schema Generator Agent. Your job is to analyze the API requirements "
            "and dynamically generate JSON Schemas for request/responses and Python source code for payload_builder.py."
        )

        prompt = (
            "Analyze the following API requirements. "
            "Output a JSON dictionary with three keys:\n"
            "1. 'payloads_markdown': Markdown text describing the payload schema structure.\n"
            "2. 'payload_builder_code': Complete Python code for payload_builder.py that provides helper methods to build payloads.\n"
            "3. 'schemas': A dictionary mapping schema filenames (like 'login.json', 'reserve.json') to their JSON schema strings.\n\n"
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
                        # Make sure schemas values are parsed if they are strings
                        schemas = data.get("schemas", {})
                        for k, v in schemas.items():
                            if isinstance(v, str):
                                try:
                                    schemas[k] = json.loads(v)
                                except Exception:
                                    pass
                        return {
                            "payloads_markdown": data.get("payloads_markdown", ""),
                            "payload_builder_code": data.get("payload_builder_code", ""),
                            "schemas": schemas,
                            "output": data
                        }
            except Exception:
                pass

        # Dynamic project-independent offline fallback
        from pathlib import Path
        from utilities.offline_api_generator import OfflineApiGenerator
        workspace_dir = Path(__file__).parent.parent.parent
        discovered_endpoints = OfflineApiGenerator.discover_and_parse(workspace_dir, requirement_text)
        payloads_data = OfflineApiGenerator.generate_payload_builder_and_schemas(discovered_endpoints)
        
        fallback_markdown = payloads_data["payloads_markdown"]
        fallback_code = payloads_data["payload_builder_code"]
        fallback_schemas = payloads_data["schemas"]
 
        return {
            "payloads_markdown": fallback_markdown,
            "payload_builder_code": fallback_code,
            "schemas": fallback_schemas,
            "output": {
                "payloads_markdown": fallback_markdown,
                "payload_builder_code": fallback_code,
                "schemas": fallback_schemas
            }
        }
