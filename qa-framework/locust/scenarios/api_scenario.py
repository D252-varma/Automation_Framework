from locust import SequentialTaskSet, task
import json

class ApiScenario(SequentialTaskSet):
    """Simulates API interactions against JSONPlaceholder endpoints."""

    @task
    def get_all_users(self):
        """Retrieve the list of users."""
        with self.client.get("/users", catch_response=True) as response:
            if response.status_code == 200:
                response.success()
            else:
                response.failure(f"Failed to fetch users. Status code: {response.status_code}")

    @task
    def get_single_user(self):
        """Retrieve a specific user profile."""
        with self.client.get("/users/2", catch_response=True) as response:
            if response.status_code == 200:
                try:
                    data = response.json()
                    if data.get("id") == 2:
                        response.success()
                    else:
                        response.failure("User ID mismatch in response.")
                except json.JSONDecodeError:
                    response.failure("Response was not valid JSON.")
            else:
                response.failure(f"Failed to fetch user 2. Status code: {response.status_code}")

    @task
    def create_user(self):
        """Register/create a new user."""
        payload = {
            "name": "Performance Tester",
            "username": "perf_user",
            "email": "perf@example.com",
            "phone": "1-234-567-8901",
            "website": "example.com"
        }
        headers = {'Content-Type': 'application/json'}
        with self.client.post("/users", data=json.dumps(payload), headers=headers, catch_response=True) as response:
            if response.status_code == 201:
                response.success()
            else:
                response.failure(f"Failed to create user. Status code: {response.status_code}")
