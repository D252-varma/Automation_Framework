import json
import time
from typing import Dict, Any, Optional
import allure
from playwright.sync_api import APIRequestContext, APIResponse
from core.logger_manager import LoggerManager

class ApiClient:
    """Wrapper around Playwright's APIRequestContext to handle API calls with structured logging and Allure attachments."""

    def __init__(self, request_context: APIRequestContext):
        self.request_context = request_context
        self.logger = LoggerManager.get_logger("api_client")

    def _log_request(self, method: str, url: str, headers: Optional[Dict[str, str]] = None, data: Any = None) -> None:
        """Logs request details before transmission."""
        self.logger.info(f"API Request: [{method}] {url}")
        if headers:
            self.logger.debug(f"Request Headers: {headers}")
        if data:
            self.logger.debug(f"Request Payload: {json.dumps(data) if isinstance(data, dict) else str(data)}")

    def _log_response(self, response: APIResponse) -> None:
        """Logs response details upon receipt."""
        self.logger.info(f"API Response: [Status {response.status} {response.status_text}]")
        self.logger.debug(f"Response Headers: {response.headers}")
        try:
            text = response.text()
            try:
                data = response.json()
                self.logger.debug(f"Response Body (JSON):\n{json.dumps(data, indent=4)}")
            except Exception:
                if text:
                    self.logger.debug(f"Response Body (Raw): {text}")
        except Exception as e:
            self.logger.warning(f"Unable to read API response body: {e}")

    def _generate_curl(self, method: str, url: str, headers: Optional[Dict[str, str]] = None, data: Any = None) -> str:
        """Generates an equivalent curl command for debugging."""
        parts = ["curl", "-X", method]
        # Inject default Content-Type if headers not specified
        has_content_type = False
        if headers:
            for k, v in headers.items():
                parts.append(f'-H "{k}: {v}"')
                if k.lower() == "content-type":
                    has_content_type = True
        if not has_content_type and data:
            parts.append('-H "Content-Type: application/json"')
            
        if data:
            data_str = json.dumps(data) if isinstance(data, dict) else str(data)
            parts.append(f"-d '{data_str}'")
        parts.append(f'"{url}"')
        return " ".join(parts)

    def _attach_allure_details(self, method: str, url: str, headers: Optional[Dict[str, str]] = None, data: Any = None, response: Optional[APIResponse] = None, duration_ms: float = 0.0) -> None:
        """Attaches API request and response data to the active Allure test case."""
        try:
            curl_cmd = self._generate_curl(method, url, headers, data)
            
            # Format Request Info
            req_headers_str = json.dumps(headers or {}, indent=2)
            req_body_str = json.dumps(data, indent=2) if isinstance(data, dict) else str(data or "")
            
            # Format Response Info
            res_headers_str = ""
            res_body_str = ""
            status_code = "N/A"
            status_text = "N/A"
            
            if response is not None:
                status_code = response.status
                status_text = response.status_text
                res_headers_str = json.dumps(dict(response.headers), indent=2)
                try:
                    res_body_str = json.dumps(response.json(), indent=2)
                except Exception:
                    res_body_str = response.text()
            
            # Construct comprehensive markdown attachment
            md_content = f"""# API Call Summary
- **Method**: {method}
- **URL**: {url}
- **Status**: {status_code} {status_text}
- **Duration**: {duration_ms:.2f} ms

## Curl Command
```bash
{curl_cmd}
```

## Request Headers
```json
{req_headers_str}
```

## Request Payload
```json
{req_body_str}
```

## Response Headers
```json
{res_headers_str}
```

## Response Body
```json
{res_body_str}
```
"""
            allure.attach(
                md_content,
                name=f"API - {method} {url.split('/')[-1] or url}",
                attachment_type=allure.attachment_type.TEXT
            )
        except Exception as e:
            self.logger.warning(f"Failed to attach API details to Allure: {e}")

    def get(self, endpoint: str, headers: Optional[Dict[str, str]] = None, params: Optional[Dict[str, Any]] = None) -> APIResponse:
        """Sends a GET request."""
        self._log_request("GET", endpoint, headers, params)
        start_time = time.perf_counter()
        try:
            response = self.request_context.get(endpoint, headers=headers, params=params)
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            
            # Store duration on response object for validators
            setattr(response, "duration_ms", duration_ms)
            
            self._log_response(response)
            self._attach_allure_details("GET", response.url, headers, params, response, duration_ms)
            return response
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self._attach_allure_details("GET", endpoint, headers, params, None, duration_ms)
            self.logger.error(f"GET request to '{endpoint}' failed: {e}", exc_info=True)
            raise

    def post(self, endpoint: str, headers: Optional[Dict[str, str]] = None, data: Any = None) -> APIResponse:
        """Sends a POST request."""
        self._log_request("POST", endpoint, headers, data)
        start_time = time.perf_counter()
        try:
            response = self.request_context.post(endpoint, headers=headers, data=data)
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            
            setattr(response, "duration_ms", duration_ms)
            
            self._log_response(response)
            self._attach_allure_details("POST", response.url, headers, data, response, duration_ms)
            return response
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self._attach_allure_details("POST", endpoint, headers, data, None, duration_ms)
            self.logger.error(f"POST request to '{endpoint}' failed: {e}", exc_info=True)
            raise

    def put(self, endpoint: str, headers: Optional[Dict[str, str]] = None, data: Any = None) -> APIResponse:
        """Sends a PUT request."""
        self._log_request("PUT", endpoint, headers, data)
        start_time = time.perf_counter()
        try:
            response = self.request_context.put(endpoint, headers=headers, data=data)
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            
            setattr(response, "duration_ms", duration_ms)
            
            self._log_response(response)
            self._attach_allure_details("PUT", response.url, headers, data, response, duration_ms)
            return response
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self._attach_allure_details("PUT", endpoint, headers, data, None, duration_ms)
            self.logger.error(f"PUT request to '{endpoint}' failed: {e}", exc_info=True)
            raise

    def patch(self, endpoint: str, headers: Optional[Dict[str, str]] = None, data: Any = None) -> APIResponse:
        """Sends a PATCH request."""
        self._log_request("PATCH", endpoint, headers, data)
        start_time = time.perf_counter()
        try:
            response = self.request_context.patch(endpoint, headers=headers, data=data)
            duration_ms = (time.perf_counter() - start_time) * 1000.0

            setattr(response, "duration_ms", duration_ms)

            self._log_response(response)
            self._attach_allure_details("PATCH", response.url, headers, data, response, duration_ms)
            return response
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self._attach_allure_details("PATCH", endpoint, headers, data, None, duration_ms)
            self.logger.error(f"PATCH request to '{endpoint}' failed: {e}", exc_info=True)
            raise

    def delete(self, endpoint: str, headers: Optional[Dict[str, str]] = None) -> APIResponse:
        """Sends a DELETE request."""
        self._log_request("DELETE", endpoint, headers)
        start_time = time.perf_counter()
        try:
            response = self.request_context.delete(endpoint, headers=headers)
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            
            setattr(response, "duration_ms", duration_ms)
            
            self._log_response(response)
            self._attach_allure_details("DELETE", response.url, headers, None, response, duration_ms)
            return response
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000.0
            self._attach_allure_details("DELETE", endpoint, headers, None, None, duration_ms)
            self.logger.error(f"DELETE request to '{endpoint}' failed: {e}", exc_info=True)
            raise
