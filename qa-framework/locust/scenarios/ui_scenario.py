from locust import SequentialTaskSet, task

class UiScenario(SequentialTaskSet):
    """Simulates UI page navigation/browsing behavior."""

    @task
    def browse_homepage(self):
        """Visit the homepage."""
        with self.client.get("/", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to load homepage. Status code: {response.status_code}")

    @task
    def check_static_resources(self):
        """Visit asset routes (simulating static file loading)."""
        # Hitting a sample asset/image/document pathway
        with self.client.get("/favicon.ico", catch_response=True) as response:
            if response.status_code in [200, 304, 404]: # allow 404 since it's just checking latency of asset path
                response.success()
            else:
                response.failure(f"Asset loading resulted in unexpected status: {response.status_code}")
