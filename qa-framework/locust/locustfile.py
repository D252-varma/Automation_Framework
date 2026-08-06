import os
import sys
from pathlib import Path

# Add project root to python path to resolve modules correctly
sys.path.insert(0, str(Path(__file__).parent.parent.absolute()))

from locust import HttpUser, between
from scenarios.api_scenario import ApiScenario
from scenarios.ui_scenario import UiScenario

class PerformanceTestUser(HttpUser):
    """
    Standard performance user that executes API and UI scenarios.
    Will fetch host URL dynamically or fall back.
    """
    wait_time = between(1, 3)
    
    # Associate task sets with their corresponding execution weights
    tasks = {
        ApiScenario: 2,
        UiScenario: 1
    }
