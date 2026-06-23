"""Built-in domains that always remain reachable."""

from __future__ import annotations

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

# Companion hostnames needed for a site to actually work (CDNs, short links, etc.).
DOMAIN_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "youtube.com": (
        "youtu.be",
        "googlevideo.com",
        "ytimg.com",
        "youtube-nocookie.com",
        "youtubei.googleapis.com",
    ),
    "google.com": (
        "googleapis.com",
        "gstatic.com",
        "googleusercontent.com",
        "ggpht.com",
    ),
    "github.com": (
        "githubusercontent.com",
        "githubassets.com",
    ),
    "reddit.com": (
        "redd.it",
        "redditstatic.com",
        "redditmedia.com",
    ),
    "facebook.com": (
        "fbcdn.net",
        "facebook.net",
    ),
    "instagram.com": (
        "cdninstagram.com",
    ),
    "tiktok.com": (
        "tiktokcdn.com",
        "tiktokv.com",
    ),
    "x.com": (
        "twitter.com",
        "twimg.com",
        "t.co",
    ),
}


def expand_domain_companions(domains: list[str]) -> list[str]:
    expanded = set(domains)
    for domain in domains:
        for extra in DOMAIN_EXPANSIONS.get(domain, ()):
            expanded.add(extra)
    return sorted(expanded)


def domain_matches(domain: str, pattern: str) -> bool:
    domain = domain.lower().rstrip(".")
    pattern = pattern.lower().rstrip(".")
    return domain == pattern or domain.endswith("." + pattern)


def is_builtin_domain(domain: str) -> bool:
    return any(domain_matches(domain, pattern) for pattern in CURSOR_BUILTIN_DOMAINS)


def effective_allowlist(user_domains: list[str]) -> list[str]:
    merged = set(expand_domain_companions(user_domains))
    merged.update(CURSOR_BUILTIN_DOMAINS)
    return sorted(merged)


def effective_blacklist(user_domains: list[str]) -> list[str]:
    blocked = [d for d in expand_domain_companions(user_domains) if not is_builtin_domain(d)]
    return sorted(set(blocked))


def is_domain_allowed(hostname: str, list_type: str, user_domains: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    if is_builtin_domain(host):
        return True
    expanded = expand_domain_companions(user_domains)
    if list_type == "whitelist":
        return any(domain_matches(host, d) for d in expanded)
    if list_type == "blacklist":
        return not any(domain_matches(host, d) for d in expanded)
    return True
