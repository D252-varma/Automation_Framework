import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import Dict, List, Optional, Type

from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("agent_registry")


class AgentRegistry:
    """Plugin architecture for agent types (changes2.md "Missing Enterprise Features"). Today,
    using an agent anywhere requires hand-importing it into orchestrator.py — there's no single
    place that knows what agents exist. This registry adds:
      1. A decorator (`@AgentRegistry.register()`) new agents can opt into for explicit naming.
      2. Filesystem auto-discovery of every BaseAgent subclass already in agents/, so every
         existing agent is registered and introspectable without editing a single one of them.

    Discovery is lazy (only runs on first get()/list_agents() call, not at import time) and
    best-effort per module — one broken/optional agent file failing to import doesn't prevent
    discovering the rest.
    """

    _registry: Dict[str, Type] = {}
    _discovered = False

    @classmethod
    def register(cls, name: str = None):
        """Class decorator for explicit registration: @AgentRegistry.register() or
        @AgentRegistry.register("custom_name"). Not required — discover() finds undecorated
        BaseAgent subclasses too — but lets a new agent pick a stable lookup name independent of
        its class name."""
        def decorator(agent_cls: Type) -> Type:
            cls._registry[name or agent_cls.__name__] = agent_cls
            return agent_cls
        return decorator

    @classmethod
    def discover(cls, force: bool = False) -> None:
        """Scans agents/*.py for BaseAgent subclasses and registers any not already present."""
        if cls._discovered and not force:
            return
        from agents.base_agent import BaseAgent

        agents_dir = Path(__file__).parent.parent / "agents"
        for module_info in pkgutil.iter_modules([str(agents_dir)]):
            module_name = f"agents.{module_info.name}"
            try:
                module = importlib.import_module(module_name)
            except Exception as e:
                logger.debug(f"Skipping agent module '{module_name}' during discovery: {e}")
                continue
            for attr in vars(module).values():
                if inspect.isclass(attr) and issubclass(attr, BaseAgent) and attr is not BaseAgent:
                    cls._registry.setdefault(attr.__name__, attr)
        cls._discovered = True

    @classmethod
    def get(cls, name: str) -> Optional[Type]:
        """Looks up an agent class by its registered name (decorator name, or class name for
        auto-discovered agents)."""
        cls.discover()
        return cls._registry.get(name)

    @classmethod
    def list_agents(cls) -> List[Dict[str, str]]:
        cls.discover()
        info = []
        for key, agent_cls in sorted(cls._registry.items()):
            doc = (agent_cls.__doc__ or "").strip().splitlines()[0] if agent_cls.__doc__ else ""
            info.append({
                "name": key,
                "class_name": agent_cls.__name__,
                "module": agent_cls.__module__,
                "summary": doc,
            })
        return info
