"""Domain normalization and validation."""

from __future__ import annotations

import re
from urllib.parse import urlparse

from strict_browse.common.allowlist import domain_matches, is_builtin_domain, is_domain_allowed

_DOMAIN_RE = re.compile(
    r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}$",
    re.IGNORECASE,
)


def normalize_domain(raw: str) -> str | None:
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
    seen: set[str] = set()
    result: list[str] = []
    for raw in raw_domains:
        domain = normalize_domain(raw)
        if domain and domain not in seen:
            seen.add(domain)
            result.append(domain)
    return sorted(result)


__all__ = [
    "domain_matches",
    "is_builtin_domain",
    "is_domain_allowed",
    "normalize_domain",
    "normalize_domain_list",
]
