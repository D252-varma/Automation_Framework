import os
from typing import Any, Dict

from agents.base_agent import BaseAgent


class BusinessFlowAgent(BaseAgent):
    """
    Generates business flow knowledge from requirement analysis, website context,
    exploration metadata, and legacy test knowledge.
    """

    def __init__(self, context=None):
        super().__init__("Business Flow Agent", constitutions=["testing", "ai-agent"], context=context)

    def execute(self, input_data: Dict[str, Any]) -> Dict[str, Any]:
        feature = input_data.get("feature", "feature")
        req_analysis = input_data.get("requirement_analysis", {})
        website_context = input_data.get("website_context", "")
        exploration = input_data.get("exploration", {})
        test_knowledge = input_data.get("test_knowledge", "")
        instructions = input_data.get("instructions", "")

        system_instruction = self.get_system_prompt(
            "You are the Business Flow Knowledge Agent. Generate a comprehensive markdown document "
            "describing end-to-end user journeys, decision points, validations, and recovery paths. "
            "Reuse requirement scenarios, website context, and exploration statistics. "
            "Do not invent API endpoints."
        )

        prompt = (
            f"Feature: {feature}\n\n"
            f"Requirement Analysis:\n{req_analysis}\n\n"
            f"Website Context:\n{website_context[:8000]}\n\n"
            f"Exploration Summary:\n{exploration}\n\n"
            f"Legacy Test Knowledge:\n{str(test_knowledge)[:4000]}\n\n"
        )
        if instructions:
            prompt += f"Additional Instructions:\n{instructions}\n"

        generated = ""
        if os.environ.get("GEMINI_API_KEY"):
            try:
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    generated = response.strip()
            except Exception:
                pass

        if not generated:
            generated = self._fallback_markdown(feature, req_analysis, exploration)

        return {
            "status": "success",
            "agent": self.name,
            "output": generated,
        }

    def _fallback_markdown(self, feature: str, req_analysis: Dict[str, Any], exploration: Dict[str, Any]) -> str:
        scenarios = req_analysis.get("scenarios", []) if isinstance(req_analysis, dict) else []
        flows = req_analysis.get("flows", []) if isinstance(req_analysis, dict) else []
        pages_crawled = exploration.get("pages_crawled", 0)
        interactive = exploration.get("interactive_elements", 0)

        lines = [
            f"# Business Flow Knowledge Graph: {feature.replace('_', ' ').title()}",
            "",
            "## Overview",
            f"Business flows mapped for `{feature}` using requirement analysis and website exploration.",
            f"Exploration captured **{pages_crawled}** pages and **{interactive}** interactive elements.",
            "",
            "## Primary User Journeys",
            "",
        ]

        if flows:
            for flow in flows:
                name = flow.get("name", "Unnamed Flow")
                steps = flow.get("steps", [])
                lines.append(f"### {name}")
                for idx, step in enumerate(steps, 1):
                    lines.append(f"{idx}. {step}")
                lines.append("")
        else:
            lines.extend([
                "### Journey 1: Discovery to Completion",
                "1. Open feature landing page",
                "2. Authenticate if login gate appears",
                "3. Complete the primary action for the module",
                "4. Review confirmation/summary details",
                "5. Proceed to payment/checkout if applicable",
                "",
            ])

        if scenarios:
            lines.extend(["## Scenario Coverage", ""])
            for scenario in scenarios:
                lines.append(f"- {scenario}")

        lines.extend([
            "",
            "## Validation Checkpoints",
            "- Verify expected page landmark before each transition",
            "- Validate business constraints (quantity limits, timers, auth gates)",
            "- Capture screenshots on failure for defect analysis",
            "",
            "## Recovery Protocols",
            "- Retry with alternate date/time when sold out",
            "- Re-authenticate on session expiry",
            "- Apply human-simulator typing when bot detection blocks actions",
        ])
        return "\n".join(lines)
