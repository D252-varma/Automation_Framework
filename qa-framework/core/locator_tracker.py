import os
import json
from core.config_manager import ConfigManager

class LocatorTracker:
    STATS_FILE = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 
        "execution", 
        "locator_stats.json"
    )

    @classmethod
    def _load_stats(cls) -> dict:
        if not os.path.exists(cls.STATS_FILE):
            # Ensure folder exists
            os.makedirs(os.path.dirname(cls.STATS_FILE), exist_ok=True)
            return {}
        try:
            with open(cls.STATS_FILE, "r") as f:
                return json.load(f)
        except Exception:
            return {}

    @classmethod
    def _save_stats(cls, stats: dict) -> None:
        try:
            os.makedirs(os.path.dirname(cls.STATS_FILE), exist_ok=True)
            with open(cls.STATS_FILE, "w") as f:
                json.dump(stats, f, indent=2)
        except Exception:
            pass

    @classmethod
    def track_success(cls, element_name: str, locator_str: str) -> None:
        stats = cls._load_stats()
        if element_name not in stats:
            stats[element_name] = {}
        if locator_str not in stats[element_name]:
            stats[element_name][locator_str] = {"success": 0, "failure": 0}
        
        stats[element_name][locator_str]["success"] += 1
        cls._save_stats(stats)

    @classmethod
    def track_failure(cls, element_name: str, locator_str: str) -> None:
        stats = cls._load_stats()
        if element_name not in stats:
            stats[element_name] = {}
        if locator_str not in stats[element_name]:
            stats[element_name][locator_str] = {"success": 0, "failure": 0}
        
        stats[element_name][locator_str]["failure"] += 1
        cls._save_stats(stats)

    @classmethod
    def get_sorted_candidates(cls, element_name: str, candidates: list) -> list:
        """
        Sorts locator candidates based on historical success rates.
        Unseen or new candidates get a default success rate of 100%.
        """
        stats = cls._load_stats().get(element_name, {})
        
        def sort_key(loc_str):
            loc_stats = stats.get(loc_str, {"success": 0, "failure": 0})
            successes = loc_stats["success"]
            failures = loc_stats["failure"]
            total = successes + failures
            if total == 0:
                return 1.0  # Unseen locators rank high by default
            return successes / total

        # Sort descending (highest success rate first)
        return sorted(candidates, key=sort_key, reverse=True)
