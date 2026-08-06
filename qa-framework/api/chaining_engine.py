from typing import Dict, Any

class ChainingEngine:
    """
    Core engine to manage state, variables, and dependencies between sequential API calls.
    Allows extracting fields from one response and injecting them into subsequent payloads.
    """
    _context: Dict[str, Any] = {}

    @classmethod
    def set(cls, key: str, value: Any) -> None:
        """Stores a value in the runtime execution context."""
        cls._context[key] = value

    @classmethod
    def get(cls, key: str, default: Any = None) -> Any:
        """Retrieves a value from the runtime execution context."""
        return cls._context.get(key, default)

    @classmethod
    def clear(cls) -> None:
        """Clears all stored context variables."""
        cls._context.clear()

    @classmethod
    def resolve_payload(cls, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        Recursively replaces string placeholders like '${var_name}' in the payload
        with actual resolved values from the execution context.
        """
        resolved = {}
        for k, v in payload.items():
            if isinstance(v, str) and v.startswith("${") and v.endswith("}"):
                var_name = v[2:-1]
                resolved[k] = cls.get(var_name, v)
            elif isinstance(v, dict):
                resolved[k] = cls.resolve_payload(v)
            else:
                resolved[k] = v
        return resolved
