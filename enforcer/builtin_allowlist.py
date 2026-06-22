"""Domains that always remain reachable so Cursor keeps working."""

from __future__ import annotations

# Derived from Cursor's product.json trusted/update/marketplace endpoints.
CURSOR_BUILTIN_DOMAINS: tuple[str, ...] = (
    "cursor.com",
    "cursor.sh",
    "cursor.so",
    "cursorapi.com",
    "cursor-cdn.com",
    "cursor-marketplace.com",
    "cursor.blob.core.windows.net",
    "downloads.cursor.com",
    "vscode-cdn.net",
    "marketplace.visualstudio.com",
    "open-vsx.org",
)


def domain_matches(domain: str, pattern: str) -> bool:
    domain = domain.lower().rstrip(".")
    pattern = pattern.lower().rstrip(".")
    return domain == pattern or domain.endswith("." + pattern)


def is_builtin_domain(domain: str) -> bool:
    return any(domain_matches(domain, pattern) for pattern in CURSOR_BUILTIN_DOMAINS)


def effective_allowlist(user_domains: list[str]) -> list[str]:
    merged = set(user_domains)
    merged.update(CURSOR_BUILTIN_DOMAINS)
    return sorted(merged)


def effective_blacklist(user_domains: list[str]) -> list[str]:
    blocked = []
    for domain in user_domains:
        if is_builtin_domain(domain):
            continue
        blocked.append(domain)
    return sorted(set(blocked))


def is_domain_allowed(hostname: str, list_type: str, user_domains: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    if is_builtin_domain(host):
        return True
    if list_type == "whitelist":
        return any(domain_matches(host, d) for d in user_domains)
    if list_type == "blacklist":
        return not any(domain_matches(host, d) for d in user_domains)
    return True


if __name__ == "__main__":
    import json
    import sys

    command = sys.argv[1]
    payload = json.loads(sys.argv[2]) if len(sys.argv) > 2 else []
    if command == "merge-whitelist":
        print(json.dumps(effective_allowlist(payload)))
    elif command == "filter-blacklist":
        print(json.dumps(effective_blacklist(payload)))
    elif command == "check":
        host, list_type = sys.argv[2], sys.argv[3]
        domains = json.loads(sys.argv[4])
        print(json.dumps({"allowed": is_domain_allowed(host, list_type, domains)}))
    else:
        raise SystemExit(f"unknown command: {command}")
