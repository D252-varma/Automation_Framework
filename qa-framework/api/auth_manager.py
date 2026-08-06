import time
from typing import Dict

class AuthManager:
    """
    Reusable Authentication Manager for storing, retrieving, and refreshing JWT tokens.
    """
    _access_token = None
    _refresh_token = None
    _token_expiry = 0

    @classmethod
    def set_tokens(cls, access_token: str, refresh_token: str, expires_in_seconds: int = 3600) -> None:
        """Saves current authentication tokens."""
        cls._access_token = access_token
        cls._refresh_token = refresh_token
        cls._token_expiry = time.time() + expires_in_seconds

    @classmethod
    def get_auth_headers(cls) -> Dict[str, str]:
        """
        Returns headers including the valid Bearer Authorization token.
        Automatically injects default test tokens if login hasn't occurred.
        """
        # Auto-refresh logic placeholder
        if cls._access_token and time.time() > cls._token_expiry:
            cls.refresh_tokens()
            
        from core.config_manager import ConfigManager
        email = ConfigManager.get_site_credential("primary_email", "dummy_user@example.com")
        token = cls._access_token or f"mock_token_{email}"
        return {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }


    @classmethod
    def refresh_tokens(cls) -> None:
        """Simulates or calls token refresh endpoint depending on api_mode."""
        from core.config_manager import ConfigManager
        import urllib.request
        import json
        
        api_mode = ConfigManager.get("api_mode", "mock")
        if api_mode == "real" and cls._refresh_token:
            print(f"[Auth] Attempting production token refresh...")
            try:
                base_url = ConfigManager.get("base_url")
                refresh_endpoint = ConfigManager.get("auth.refresh_endpoint", "/api/v1/auth/refresh")
                # Remove trailing/leading slashes to form valid url
                if not base_url.endswith("/") and not refresh_endpoint.startswith("/"):
                    refresh_url = f"{base_url}/{refresh_endpoint}"
                else:
                    refresh_url = f"{base_url}{refresh_endpoint}"
                
                payload = {
                    "refresh_token": cls._refresh_token,
                    "client_id": ConfigManager.get_credential("client_id", ""),
                    "client_secret": ConfigManager.get_credential("client_secret", "")
                }
                
                req = urllib.request.Request(
                    refresh_url,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST"
                )
                
                with urllib.request.urlopen(req, timeout=10) as response:
                    data = json.loads(response.read().decode("utf-8"))
                    cls._access_token = data.get("access_token")
                    cls._refresh_token = data.get("refresh_token", cls._refresh_token)
                    expires_in = data.get("expires_in", 3600)
                    cls._token_expiry = time.time() + expires_in
                    print("[Auth] Production tokens refreshed successfully.")
            except Exception as e:
                print(f"[Auth] Production token refresh failed: {e}. Falling back to mock token renewal.")
                cls._token_expiry = time.time() + 3600
        else:
            # Under mock or no refresh token, reset expiry
            if cls._refresh_token:
                cls._token_expiry = time.time() + 3600
                print("[Auth] Tokens refreshed successfully (Mock/Fallback).")

