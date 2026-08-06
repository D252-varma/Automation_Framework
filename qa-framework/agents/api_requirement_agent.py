import os
from agents.base_agent import BaseAgent
from typing import Dict, Any

class ApiRequirementAgent(BaseAgent):
    """
    API Requirement Analysis Agent.
    Analyzes API requirements and generates api_requirements.md and api_context.md.
    """

    def __init__(self):
        super().__init__("API Requirement Analysis Agent", constitutions=[])

    def execute(self, requirement_text: str, legacy_knowledge: str = "") -> Dict[str, Any]:
        """
        Analyzes business requirements and integrates legacy testing knowledge to generate structured API documentation.
        """
        system_instruction = self.get_system_prompt(
            "You are the API Requirement Analysis Agent. Your job is to analyze the business requirements and "
            "historical legacy test knowledge, merge them dynamically, deduplicate overlapping rules, and generate "
            "structured API requirements (api_requirements.md) and API context (api_context.md) with comprehensive coverage."
        )

        prompt = (
            "Analyze the following requirements and output a JSON dictionary with two keys:\n"
            "1. 'requirements_markdown': Content for api_requirements.md listing all endpoints, methods, parameters, and rules.\n"
            "2. 'context_markdown': Content for api_context.md detailing Auth flows, Endpoint catalogs, dependencies, headers, rate limits, error codes, and security considerations.\n\n"
            f"Requirements:\n{requirement_text}\n\n"
        )
        if legacy_knowledge:
            prompt += f"Legacy Test Knowledge / Extracted Rules:\n{legacy_knowledge}\n\n"
            prompt += "Ensure you merge the legacy knowledge, adding any missing negative cases, security policies, token rules, or parameter limits.\n\n"

        prompt += "Output the JSON dictionary."

        generated_code = ""
        if os.environ.get("GEMINI_API_KEY"):
            try:
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    import json
                    import re
                    json_match = re.search(r"({[\s\S]*})", response)
                    if json_match:
                        data = json.loads(json_match.group(1))
                        return {
                            "feature": "event_ticket_reservation",
                            "requirements_markdown": data.get("requirements_markdown", ""),
                            "context_markdown": data.get("context_markdown", ""),
                            "output": data
                        }
            except Exception:
                pass

        # Dynamic project-independent offline fallback
        from pathlib import Path
        from utilities.offline_api_generator import OfflineApiGenerator
        workspace_dir = Path(__file__).parent.parent.parent
        discovered_endpoints = OfflineApiGenerator.discover_and_parse(workspace_dir, requirement_text)
        req_context = OfflineApiGenerator.generate_requirements_and_context(discovered_endpoints)
        
        fallback_requirements = req_context["requirements_markdown"]
        fallback_context = req_context["context_markdown"]
        
        feature_name = "api_flows"
        if discovered_endpoints:
            parts = [p for p in discovered_endpoints[0]["path"].split("/") if p and p not in ("api", "v1", "v2")]
            if parts:
                feature_name = parts[0]

        return {
            "feature": feature_name,
            "requirements_markdown": fallback_requirements,
            "context_markdown": fallback_context,
            "output": {
                "feature": feature_name,
                "requirements_markdown": fallback_requirements,
                "context_markdown": fallback_context
            }
        }
