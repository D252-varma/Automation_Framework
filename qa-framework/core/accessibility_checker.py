import json
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

REALISTIC_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

# Response headers commonly added by WAF/anti-bot edge services, checked alongside the page-text
# indicators already used by core/eil.py's live-page detection (single source of truth for those).
WAF_HEADER_SIGNATURES = ["cf-ray", "cf-mitigated", "x-akamai-request-id", "x-datadome", "x-sucuri-id", "x-perimeterx"]


class AccessibilityChecker:
    """
    Pre-flight "Website Accessibility Check" (changes2.md): run before exploration/execution
    begins to distinguish a framework bug from an application issue from an environment issue
    (DNS/TLS/network/WAF-blocked-datacenter-IP) instead of failing confusingly partway through a
    live browser run. Uses only stdlib networking — no Playwright/browser launch required, so
    this is fast and can run as a cheap first step.
    """

    @staticmethod
    def check(url: str, timeout: int = 15) -> Dict[str, Any]:
        report: Dict[str, Any] = {
            "url": url,
            "accessible": False,
            "stage_failed": None,
            "status_code": None,
            "classification": None,
            "cause": "",
            "recommendation": "",
        }

        parsed = urlparse(url)
        hostname = parsed.hostname
        if not hostname:
            report.update(
                stage_failed="url",
                classification="framework_issue",
                cause=f"'{url}' is not a valid absolute URL.",
                recommendation="Check the active site adapter's base_url (config/sites/<site>.yaml).",
            )
            return report

        # 1. DNS
        try:
            socket.gethostbyname(hostname)
        except socket.gaierror as e:
            report.update(
                stage_failed="dns",
                classification="environment_issue",
                cause=f"DNS resolution failed for '{hostname}': {e}",
                recommendation="Check network/DNS configuration in this environment.",
            )
            return report

        # 2. Connect / TLS / HTTP status
        request = urllib.request.Request(url, headers=REALISTIC_HEADERS)
        status_code = None
        headers: Dict[str, str] = {}
        body = ""
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                status_code = response.status
                headers = {k.lower(): v for k, v in response.getheaders()}
                body = response.read(20000).decode("utf-8", errors="ignore")
        except urllib.error.HTTPError as e:
            status_code = e.code
            headers = {k.lower(): v for k, v in e.headers.items()} if e.headers else {}
            try:
                body = e.read(20000).decode("utf-8", errors="ignore")
            except Exception:
                body = ""
        except ssl.SSLError as e:
            report.update(
                stage_failed="tls",
                classification="environment_issue",
                cause=f"TLS handshake failed for '{hostname}': {e}",
                recommendation="Check TLS/certificate trust in this environment.",
            )
            return report
        except (urllib.error.URLError, socket.timeout, TimeoutError) as e:
            report.update(
                stage_failed="connect",
                classification="environment_issue",
                cause=f"Could not connect to '{hostname}': {e}",
                recommendation=(
                    "This environment's network may be unable to reach the site (firewall, proxy, "
                    "or the site blocking this network's outbound IP range). Try again from a "
                    "different network (e.g. a local machine instead of a cloud sandbox)."
                ),
            )
            return report

        report["status_code"] = status_code

        # 3. WAF / bot-challenge signature detection
        body_lower = body.lower()
        try:
            from core.eil import ExecutionIntelligenceLayer
            challenge_indicators = ExecutionIntelligenceLayer.BOT_CHALLENGE_INDICATORS
        except Exception:
            challenge_indicators = []
        waf_indicator_hit = next((ind for ind in challenge_indicators if ind in body_lower), None)
        waf_header_hit = next((h for h in WAF_HEADER_SIGNATURES if h in headers), None)

        # A WAF/CDN header (e.g. cf-ray) alone means nothing — huge numbers of sites sit behind
        # Cloudflare/Akamai for completely normal traffic and still return 200. Only treat it as a
        # blocking signal when paired with a non-2xx/3xx status; a bot-challenge page's *text* is a
        # strong signal on its own regardless of status code, and a bare 403 always counts.
        is_success_status = status_code is not None and 200 <= status_code < 400
        blocked = waf_indicator_hit or status_code == 403 or (waf_header_hit and not is_success_status)

        if blocked:
            detail_parts = []
            if waf_indicator_hit:
                detail_parts.append(f"matched bot-challenge page text '{waf_indicator_hit}'")
            if waf_header_hit:
                detail_parts.append(f"matched WAF header '{waf_header_hit}'")
            detail = f" ({', '.join(detail_parts)})" if detail_parts else ""
            report.update(
                stage_failed="http",
                classification="environment_issue",
                cause=(
                    f"Received HTTP {status_code}{detail}. This commonly happens when the target "
                    "site blocks automated/datacenter traffic rather than a real code defect."
                ),
                recommendation=(
                    "Run this framework from a residential/trusted network instead of a cloud "
                    "sandbox, or arrange allowlisting with the site owner if this is an authorized "
                    "test target."
                ),
            )
            return report

        if status_code and status_code >= 500:
            report.update(
                stage_failed="http",
                classification="application_issue",
                cause=f"Target site returned HTTP {status_code} (server error).",
                recommendation="This looks like an application-side issue on the target site, not the framework.",
            )
            return report

        if status_code and status_code >= 400:
            report.update(
                stage_failed="http",
                classification="application_issue",
                cause=f"Target site returned HTTP {status_code}.",
                recommendation="Verify the URL/path is correct and doesn't require authentication.",
            )
            return report

        report["accessible"] = True
        report["cause"] = "Site responded normally."
        return report

    @staticmethod
    def write_report(report: Dict[str, Any], dest_dir: Path) -> None:
        dest_dir.mkdir(parents=True, exist_ok=True)
        with open(dest_dir / "accessibility_report.json", "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)

        lines = [
            "# Website Accessibility Report",
            "",
            f"- **URL**: {report['url']}",
            f"- **Accessible**: {report['accessible']}",
            f"- **HTTP Status**: {report.get('status_code', 'N/A')}",
        ]
        if not report["accessible"]:
            lines += [
                f"- **Stage Failed**: {report['stage_failed']}",
                f"- **Classification**: {report['classification']}",
                f"- **Cause**: {report['cause']}",
                f"- **Recommendation**: {report['recommendation']}",
            ]
        with open(dest_dir / "accessibility_report.md", "w", encoding="utf-8") as f:
            f.write("\n".join(lines))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python -m core.accessibility_checker <url>")
        sys.exit(1)
    target = sys.argv[1]
    started = time.time()
    result = AccessibilityChecker.check(target)
    result["duration_seconds"] = round(time.time() - started, 2)
    print(json.dumps(result, indent=2))
