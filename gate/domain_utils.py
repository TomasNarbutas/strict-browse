"""Domain normalization and validation for strict-browse."""

from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlparse

_ENFORCER_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "enforcer"))
if _ENFORCER_DIR not in sys.path:
    sys.path.insert(0, _ENFORCER_DIR)

from builtin_allowlist import is_builtin_domain  # noqa: E402

_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$",
    re.IGNORECASE,
)


def normalize_domain(raw: str) -> str | None:
    """Normalize user input to a bare domain, or None if invalid."""
    text = raw.strip().lower()
    if not text:
        return None

    if "://" not in text:
        text = "http://" + text

    parsed = urlparse(text)
    host = parsed.hostname
    if not host:
        return None

    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]

    if not _DOMAIN_RE.match(host):
        return None

    return host


def normalize_domain_list(raw_domains: list[str]) -> list[str]:
    """Normalize, dedupe, and sort a list of domains."""
    seen: set[str] = set()
    result: list[str] = []
    for raw in raw_domains:
        domain = normalize_domain(raw)
        if domain and domain not in seen:
            seen.add(domain)
            result.append(domain)
    return sorted(result)


def domain_matches(domain: str, pattern: str) -> bool:
    """Return True if domain equals pattern or is a subdomain of pattern."""
    domain = domain.lower().rstrip(".")
    pattern = pattern.lower().rstrip(".")
    return domain == pattern or domain.endswith("." + pattern)


def is_domain_allowed(domain: str, list_type: str, domains: list[str]) -> bool:
    """Check whether a domain is allowed under whitelist/blacklist rules."""
    if is_builtin_domain(domain):
        return True
    if list_type == "whitelist":
        return any(domain_matches(domain, d) for d in domains)
    if list_type == "blacklist":
        return not any(domain_matches(domain, d) for d in domains)
    return True
