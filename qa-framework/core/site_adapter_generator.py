import os
import urllib.error
import urllib.request
import yaml
from pathlib import Path
from urllib.parse import urlparse
from core.logger_manager import LoggerManager

logger = LoggerManager.get_logger("site_adapter_generator")

class AutoSiteAdapterGenerator:
    """
    Automated Site Adapter Scaffolding & Generation Engine.
    Enables zero-touch onboarding for any arbitrary website URL by auto-generating
    a valid `config/sites/<site_name>.yaml` adapter file during pipeline preparation if absent.

    Gap 2 (pain-point.md): the `modules` block is a templated guess (`/login`, `/search`, etc.),
    not something discovered from the live site — "probing" previously overstated what this
    does. Each guessed path now gets a cheap, best-effort HEAD-request reachability check
    (see _path_reachable) before being kept in the generated adapter, so a guess that's clearly
    wrong (404) doesn't sit in the config looking verified. This is still not real crawling/DOM
    inspection — that's what Website Exploration (Stage 5) is for — just a lightweight sanity
    filter on the scaffold.
    """

    @classmethod
    def _path_reachable(cls, url: str, timeout: float = 3.0) -> bool:
        """Best-effort reachability check for a guessed module path. Network errors are treated
        as "unverified", not fatal — adapter generation must never block on this."""
        try:
            req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status < 400
        except urllib.error.HTTPError as e:
            return e.code < 400
        except Exception:
            return False

    @classmethod
    def ensure_site_adapter(cls, base_url: str, site_name: str = None) -> Path:
        """
        Scaffolds a site adapter YAML file for `base_url` if one does not already exist, with a
        lightweight reachability check on each guessed module path (see _path_reachable).
        Returns the Path to the active site adapter file.
        """
        if not base_url:
            base_url = "https://example.com"

        parsed = urlparse(base_url if base_url.startswith("http") else f"https://{base_url}")
        domain = parsed.netloc or parsed.path or "example.com"
        clean_domain = domain.replace("www.", "")

        if not site_name:
            site_name = clean_domain.split(".")[0].lower()

        config_dir = Path(__file__).parent.parent / "config" / "sites"
        config_dir.mkdir(parents=True, exist_ok=True)

        adapter_path = config_dir / f"{site_name}.yaml"
        if adapter_path.exists():
            logger.info(f"[AutoSiteAdapter] Site adapter already exists for '{site_name}' at {adapter_path}")
            return adapter_path

        logger.info(f"[AutoSiteAdapter] Auto-generating site adapter for domain '{clean_domain}' (site: '{site_name}')...")

        display_name = clean_domain.split(".")[0].capitalize()
        scheme = parsed.scheme or "https"
        root_url = f"{scheme}://{domain}"

        # "home" is the base_url itself -- always kept, no need to re-verify. The other guessed
        # paths are common conventions, not anything discovered from this specific site, so each
        # gets a cheap reachability check before being trusted (Gap 2).
        candidate_modules = {"auth": "/login", "search": "/search"}
        verified_modules = {"home": "/"}
        for name, path in candidate_modules.items():
            if cls._path_reachable(f"{root_url}{path}"):
                verified_modules[name] = path
            else:
                logger.info(f"[AutoSiteAdapter] Guessed module path '{path}' was not reachable; omitting from generated adapter.")

        site_adapter_content = {
            "display_name": display_name,
            "domain": clean_domain,
            "base_urls": {
                "qa": root_url,
                "uat": f"{scheme}://uat.{domain}",
                "prod": root_url,
            },
            "credentials": {
                "primary_email_key": f"{site_name}_email",
                "primary_password_key": f"{site_name}_password",
            },
            "modules": verified_modules,
            "default_feature": f"{site_name}_main",
            "_metadata": {
                "generator": "AutoSiteAdapterGenerator",
                "auto_generated": True,
            }
        }

        with open(adapter_path, "w", encoding="utf-8") as f:
            yaml.dump(site_adapter_content, f, default_flow_style=False, sort_keys=False)

        logger.info(f"[AutoSiteAdapter] Successfully auto-generated site adapter at '{adapter_path}'")
        return adapter_path
