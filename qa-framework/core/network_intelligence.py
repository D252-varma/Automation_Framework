import json
import re
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urlparse

MASK = "***MASKED***"
SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie", "x-api-key", "x-auth-token"}
AUTH_FLOW_KEYWORDS = ("login", "auth", "token", "refresh", "oauth")
MAX_BODY_CHARS = 2000

# Framework-generated / resource-identifier path segments (numeric IDs, UUIDs, long hashes) —
# same spirit as utilities/auto_element_capturer.py's dynamic-ID detection, applied to URL path
# segments instead of DOM attributes, so /bookings/48213 and /bookings/91007 group together.
_NUMERIC_SEGMENT = re.compile(r"^\d+$")
_HASH_OR_UUID_SEGMENT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$|^[0-9a-fA-F]{16,}$"
)


class NetworkIntelligenceEngine:
    """
    Captures and summarizes live network traffic observed during test execution (Network
    Intelligence: XHR/Fetch/GraphQL requests, headers, payloads, responses, auth-flow/token
    endpoints, status codes) into a grouped, human-readable "observed API documentation"
    artifact — distinct from agents/api_documentation_agent.py's static spec-driven docs.
    """

    @staticmethod
    def _mask_headers(headers: Dict[str, str]) -> Dict[str, str]:
        masked = {}
        for key, value in (headers or {}).items():
            masked[key] = MASK if key.lower() in SENSITIVE_HEADERS else value
        return masked

    @staticmethod
    def _is_graphql(url: str, payload: str) -> bool:
        if url.rstrip("/").lower().endswith("/graphql"):
            return True
        if payload:
            stripped = payload.lstrip()
            if stripped.startswith("{") and ('"query"' in payload or '"mutation"' in payload):
                return True
        return False

    @staticmethod
    def _is_auth_flow(url: str) -> bool:
        url_lower = url.lower()
        return any(keyword in url_lower for keyword in AUTH_FLOW_KEYWORDS)

    @classmethod
    def build_entry(cls, response: Any) -> Dict[str, Any]:
        """Builds one captured network-log entry from a Playwright Response object. Called from
        conftest.py's page.on("response", ...) listener — kept side-effect-free and defensive
        (every field individually best-effort) since a listener error must never break a test."""
        request = response.request
        url = response.url
        method = request.method

        request_headers = cls._mask_headers(_safe(lambda: dict(request.headers), {}))
        response_headers = cls._mask_headers(_safe(lambda: dict(response.headers), {}))

        request_content_type = request_headers.get("content-type", "")
        response_content_type = response_headers.get("content-type", "")

        request_payload = _safe(lambda: request.post_data, None)
        if request_payload and not ("json" in request_content_type or "graphql" in request_content_type):
            request_payload = None
        if request_payload:
            request_payload = request_payload[:MAX_BODY_CHARS]

        response_body_sample = None
        if "json" in response_content_type:
            body_text = _safe(lambda: response.text(), None)
            if body_text:
                response_body_sample = body_text[:MAX_BODY_CHARS]

        return {
            "url": url,
            "status": response.status,
            "method": method,
            "request_headers": request_headers,
            "response_headers": response_headers,
            "request_payload": request_payload,
            "response_body_sample": response_body_sample,
            "is_graphql": cls._is_graphql(url, request_payload or ""),
            "is_auth_flow": cls._is_auth_flow(url),
        }

    @staticmethod
    def normalize_path(path: str) -> str:
        """Replaces numeric/UUID/hash-looking path segments with {id} so different resource
        instances of the same endpoint group together (e.g. /bookings/48213 -> /bookings/{id})."""
        segments = [s for s in path.split("/") if s]
        normalized = [
            "{id}" if (_NUMERIC_SEGMENT.match(s) or _HASH_OR_UUID_SEGMENT.match(s)) else s
            for s in segments
        ]
        return "/" + "/".join(normalized)

    @classmethod
    def summarize(cls, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Groups captured entries by (method, normalized path), collecting observed status
        codes and one representative masked example request/response per group."""
        groups: Dict[str, Dict[str, Any]] = {}
        for entry in entries:
            try:
                parsed = urlparse(entry["url"])
                norm_path = cls.normalize_path(parsed.path)
                key = f"{entry['method']} {norm_path}"
                group = groups.setdefault(key, {
                    "method": entry["method"],
                    "path": norm_path,
                    "host": parsed.netloc,
                    "status_codes": set(),
                    "is_graphql": False,
                    "is_auth_flow": False,
                    "example": None,
                })
                group["status_codes"].add(entry.get("status"))
                group["is_graphql"] = group["is_graphql"] or entry.get("is_graphql", False)
                group["is_auth_flow"] = group["is_auth_flow"] or entry.get("is_auth_flow", False)
                if group["example"] is None:
                    group["example"] = entry
            except Exception:
                continue

        for group in groups.values():
            group["status_codes"] = sorted(c for c in group["status_codes"] if c is not None)

        return {"endpoints": list(groups.values()), "total_requests": len(entries)}

    @staticmethod
    def to_markdown(summary: Dict[str, Any]) -> str:
        lines = [
            "# Observed API Documentation (Network Intelligence)",
            "",
            "Auto-generated from live network traffic captured during test execution — "
            "distinct from the pre-execution, spec-driven `api_documentation.md`.",
            "",
            f"- **Total requests observed**: {summary['total_requests']}",
            f"- **Distinct endpoints**: {len(summary['endpoints'])}",
            "",
        ]
        for group in sorted(summary["endpoints"], key=lambda g: (g["path"], g["method"])):
            tags = []
            if group["is_graphql"]:
                tags.append("GraphQL")
            if group["is_auth_flow"]:
                tags.append("Auth Flow")
            tag_str = f" _{', '.join(tags)}_" if tags else ""
            lines.append(f"## {group['method']} {group['path']}{tag_str}")
            lines.append(f"- **Host**: {group['host']}")
            lines.append(f"- **Status codes observed**: {', '.join(str(c) for c in group['status_codes']) or 'N/A'}")
            example = group.get("example") or {}
            if example.get("request_payload"):
                lines.append(f"- **Example request payload**: `{example['request_payload'][:300]}`")
            if example.get("response_body_sample"):
                lines.append(f"- **Example response sample**: `{example['response_body_sample'][:300]}`")
            lines.append("")
        return "\n".join(lines)

    @classmethod
    def write_artifacts(cls, entries: List[Dict[str, Any]], dest_dir: Path) -> None:
        """Summarizes captured entries and writes observed_api_endpoints.json +
        observed_api_documentation.md into dest_dir. No-op (but never raises) if no traffic was
        captured this session."""
        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            summary = cls.summarize(entries)

            json_path = dest_dir / "observed_api_endpoints.json"
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(summary, f, indent=2)

            md_path = dest_dir / "observed_api_documentation.md"
            with open(md_path, "w", encoding="utf-8") as f:
                f.write(cls.to_markdown(summary))
        except Exception as e:
            print(f"[NetworkIntelligenceEngine] Failed to write artifacts: {e}")


def _safe(fn, default):
    try:
        return fn()
    except Exception:
        return default
