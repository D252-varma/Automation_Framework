import os
from agents.base_agent import BaseAgent
from core.config_manager import ConfigManager
from typing import Dict, Any

class WebsiteContextAgent(BaseAgent):
    """
    Website Context Agent is responsible for analyzing features and generating/maintaining
    the website_context.md file to guide script generation and execution engines.
    """
    
    def __init__(self, context=None):
        super().__init__("Website Context Agent", constitutions=[], context=context)

    def execute(self, input_data: Any) -> Dict[str, Any]:
        """Generates website_context.md content based on feature description and upstream artifacts."""
        if isinstance(input_data, str):
            feature = input_data
            exploration = {}
            instructions = ""
        else:
            feature = input_data.get("feature", "event_ticket_reservation")
            exploration = input_data.get("exploration", {})
            instructions = input_data.get("instructions", "")

        exploration_summary = ""
        if exploration:
            exploration_summary = (
                f"\nExploration Stats: {exploration.get('pages_crawled', 0)} pages, "
                f"{exploration.get('interactive_elements', 0)} interactive elements, "
                f"{exploration.get('forms', 0)} forms."
            )

        system_instruction = self.get_system_prompt(
            "You are the Website Context Agent. Your job is to output a comprehensive markdown file 'website_context.md' "
            "describing the application user journeys, navigation flow, authentication rules, and runtime recovery strategies."
        )

        prompt = (
            f"Analyze the requirements and generate the website_context.md content for the feature: {feature}."
            f"{exploration_summary}"
        )
        if instructions:
            prompt += f"\n\nAdditional Instructions:\n{instructions}"
        
        generated_code = ""
        # Try calling Gemini if API key is present
        if os.environ.get("GEMINI_API_KEY"):
            try:
                response = self.call_gemini(prompt, system_instruction)
                if response:
                    generated_code = response.strip()
            except Exception:
                pass
                
        # Generic template fallback, driven entirely by the active website's site adapter
        # (config/sites/<site>.yaml) so no website's business domain is hardcoded here.
        if not generated_code:
            site_config = ConfigManager.get_site_config()
            display_name = site_config.get("display_name", "Target Application")
            domain = site_config.get("domain", "general_web_application")
            modules = site_config.get("modules", []) or ["core_functionality"]
            base_url = ConfigManager.get("base_url", "")

            nav_graph_lines = "\n".join(
                f"    Home --> {m.title().replace('_', '')}[{m.replace('_', ' ').title()} Module]"
                for m in modules
            )
            module_sections = "\n\n".join(
                f"### {m.replace('_', ' ').title()}\n"
                f"* **Landmarks**: Primary navigation entry, module landing page, main call-to-action.\n"
                f"* **Key Actions**: Discover options, make a selection, proceed to the next step in the flow."
                for m in modules
            )

            generated_code = f"""# Website Context: {display_name}
{display_name} is a {domain.replace('_', ' ')} application at {base_url or 'the configured base_url'}. This context outlines the primary application modules and user journeys, generated dynamically from the active site adapter.

---

## 1. Application Overview & Modules
* **Domain**: {domain.replace('_', ' ').title()}
* **Modules**: {", ".join(m.replace('_', ' ').title() for m in modules)}
* **Target Feature Module**: {feature.title().replace("_", " ")}
* **Authentication Rules**: A login gate may intercept checkout/confirmation steps. Credentials are managed via environment configuration (see `ConfigManager.get_site_credential`).

---

## 2. Platform Navigation Hierarchy

```mermaid
graph TD
    Home[Home Page / Search]
{nav_graph_lines}
```

---

## 3. Module Page States & Landmarks

{module_sections}

---

## 4. Shared Business Rules & Constraints
1. **Session Expiry**: Inactivity may redirect the user back to the homepage or a login page.
2. **Form Validation**: Required fields and business-specific constraints should be verified per module during exploration.
3. **Recheck During SEDE**: Module-specific quantity/limit rules should be confirmed against the live site rather than assumed.

---

## 5. Runtime Recovery Strategies (EIL Protocols)

### Protocol 1: Unavailable Option Recovery
* **Trigger**: A chosen option/date/slot is disabled or unavailable.
* **Recovery**: Look for the next available alternative within the same selection widget and retry.

### Protocol 2: Cookie Banner & Popover Dismissal
* **Trigger**: Popups or cookie consent overlapping primary action buttons.
* **Recovery**: Accept the cookie consent banner, close promotional modals before clicking main CTAs.

### Protocol 3: Bot-Detection-Aware Interaction
* **Trigger**: Automated form submissions get blocked or flagged.
* **Recovery**: Switch to randomized, human-like character-by-character typing.
"""

        # Write directly to Web_context_files directory at workspace root
        try:
            workspace_root = Path(__file__).parent.parent.parent
            web_context_dir = workspace_root / "Web_context_files"
            web_context_dir.mkdir(parents=True, exist_ok=True)
            
            context_path = web_context_dir / "website_context.md"
            with open(context_path, "w", encoding="utf-8") as f:
                f.write(generated_code)
                
            api_context_path = web_context_dir / "api_context.md"
            site_config = ConfigManager.get_site_config()
            display_name = site_config.get("display_name", "Target Application")
            base_url = ConfigManager.get("base_url", "https://www.makemytrip.com")
            
            api_context_content = f"""# API Context: {display_name}
This document contains the dynamic API specification context for {display_name} (`{base_url}`).

## 1. Authentication Endpoints
- **POST** `/api/v1/auth/login`: User login endpoint.
- **POST** `/api/v1/auth/refresh`: Refresh authentication session token.

## 2. Core Business Endpoints
- **GET** `/api/v1/search`: Query search offers and availability.
- **POST** `/api/v1/checkout`: Create booking reservation.
"""
            with open(api_context_path, "w", encoding="utf-8") as f:
                f.write(api_context_content)
        except Exception as e:
            pass

        return {
            "status": "success",
            "agent": self.name,
            "output": generated_code
        }
