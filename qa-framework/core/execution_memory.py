import os
import yaml
from pathlib import Path
from typing import Dict, Any

class ExecutionMemory:
    """Manages the local YAML execution memory database for AI context retention."""
    
    _memory_path = Path(__file__).parent.parent / "artifacts" / "execution_memory.yaml"

    @classmethod
    def _ensure_dir(cls):
        cls._memory_path.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def load_memory(cls) -> Dict[str, Any]:
        """Loads execution memory from the localized YAML file."""
        cls._ensure_dir()
        if not cls._memory_path.exists():
            # Seed with default schema
            default_mem = {
                "successful_configurations": {},
                "popups_handled": [],
                "preferred_inputs": {
                    "username": "test_user",
                    "email": "test_user@example.com",
                    "search_query": "Dune"
                },
                "cookie_injection_patterns": {},
                "healed_locators_success_rate": {}
            }
            cls.save_memory(default_mem)
            return default_mem

        try:
            with open(cls._memory_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    @classmethod
    def save_memory(cls, data: Dict[str, Any]) -> None:
        """Saves execution memory to the localized YAML file."""
        cls._ensure_dir()
        try:
            with open(cls._memory_path, "w", encoding="utf-8") as f:
                yaml.safe_dump(data, f, default_flow_style=False)
        except Exception:
            pass

    @classmethod
    def update_key(cls, category: str, key: str, value: Any) -> None:
        """Helper to update a specific category and key in the memory database."""
        mem = cls.load_memory()
        if category not in mem:
            mem[category] = {}
        if isinstance(mem[category], dict):
            mem[category][key] = value
        elif isinstance(mem[category], list) and value not in mem[category]:
            mem[category].append(value)
        cls.save_memory(mem)

    @classmethod
    def get_value(cls, category: str, key: str, default: Any = None) -> Any:
        """Helper to retrieve a value from the memory database."""
        mem = cls.load_memory()
        category_data = mem.get(category, {})
        if isinstance(category_data, dict):
            return category_data.get(key, default)
        return default
