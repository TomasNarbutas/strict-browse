"""Built-in domains that always remain reachable."""

from __future__ import annotations

from strict_browse.common.config import ALWAYS_BLOCK_DOMAINS, SIMPLE_BLOCK_DOMAINS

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

# Companion playback marker: DNS and WebsiteFilter leave browsing reachable.
NAVIGATION_ONLY_ENTRIES: frozenset[str] = frozenset({"youtube.com"})

# No permanent navigation-only blocks; explicit Strict entries still apply.
ALWAYS_NAV_BLOCK: tuple[str, ...] = ()

NAVIGATION_ONLY_HOSTS: dict[str, tuple[str, ...]] = {
    "youtube.com": ("youtube.com", "youtu.be"),
}

# Pseudo-domains ending in .all expand to a site plus its CDNs (for lists + DNS).
DOMAIN_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "youtube.com.all": (
        "youtube.com",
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
    "discord.com": (
        "discordapp.com",
        "discord.gg",
        "discordapp.net",
        "discord.media",
        "discordapp.com",
    ),
}


def expand_domain_companions(domains: list[str]) -> list[str]:
    """Resolve .all entries to real hostnames for DNS rules."""
    expanded: set[str] = set()
    for domain in domains:
        companions = DOMAIN_EXPANSIONS.get(domain)
        if companions:
            expanded.update(companions)
            if not domain.endswith(".all"):
                expanded.add(domain)
        else:
            expanded.add(domain)
    return sorted(expanded)


def host_matches_entry(host: str, entry: str) -> bool:
    nav_hosts = NAVIGATION_ONLY_HOSTS.get(entry)
    if nav_hosts:
        return any(domain_matches(host, companion) for companion in nav_hosts)
    if domain_matches(host, entry):
        return True
    companions = DOMAIN_EXPANSIONS.get(entry)
    if companions:
        return any(domain_matches(host, companion) for companion in companions)
    return False


def domain_matches(domain: str, pattern: str) -> bool:
    domain = domain.lower().rstrip(".")
    pattern = pattern.lower().rstrip(".")
    return domain == pattern or domain.endswith("." + pattern)


def is_builtin_domain(domain: str) -> bool:
    return any(domain_matches(domain, pattern) for pattern in CURSOR_BUILTIN_DOMAINS)


def always_nav_hosts() -> list[str]:
    hosts: set[str] = set()
    for entry in ALWAYS_NAV_BLOCK:
        hosts.update(NAVIGATION_ONLY_HOSTS.get(entry, (entry,)))
    return sorted(hosts)


def is_permanently_blocked(host: str) -> bool:
    return any(host_matches_entry(host, entry) for entry in (*ALWAYS_BLOCK_DOMAINS, *ALWAYS_NAV_BLOCK))


def effective_allowlist(user_domains: list[str]) -> list[str]:
    merged = set(expand_domain_companions(user_domains))
    merged.update(CURSOR_BUILTIN_DOMAINS)
    blocked = set(effective_blacklist([])) | set(always_nav_hosts())
    # Firefox exceptions override blocks, including blocked children of an allowed parent.
    return sorted(d for d in merged if not any(
        domain_matches(d, denied) or domain_matches(denied, d) for denied in blocked
    ))


def effective_blacklist(user_domains: list[str]) -> list[str]:
    """Hard blocks for DNS and WebsiteFilter; navigation-only entries stay extension-owned."""
    dns_entries = [
        d for d in (*SIMPLE_BLOCK_DOMAINS, *ALWAYS_BLOCK_DOMAINS, *user_domains)
        if d not in NAVIGATION_ONLY_ENTRIES
    ]
    blocked = [d for d in expand_domain_companions(dns_entries) if not is_builtin_domain(d)]
    return sorted(set(blocked))


def navigation_blocked_hosts(user_domains: list[str], list_type: str) -> list[str]:
    """Hosts the Firefox extension should block for top-level navigation."""
    if list_type == "free":
        return sorted(set(expand_domain_companions(list(ALWAYS_BLOCK_DOMAINS))) | set(always_nav_hosts()))
    hosts = set(effective_blacklist(user_domains if list_type == "blacklist" else []))
    hosts.update(always_nav_hosts())
    if list_type != "blacklist":
        return sorted(hosts)
    for entry in user_domains:
        nav = NAVIGATION_ONLY_HOSTS.get(entry)
        if nav:
            hosts.update(nav)
    return sorted(hosts)


def is_domain_allowed(hostname: str, list_type: str, user_domains: list[str]) -> bool:
    host = hostname.lower().rstrip(".")
    if is_permanently_blocked(host):
        return False
    if is_builtin_domain(host):
        return True
    if list_type == "whitelist":
        return any(domain_matches(host, entry) for entry in effective_allowlist(user_domains))
    if list_type == "blacklist":
        return not any(domain_matches(host, entry) for entry in navigation_blocked_hosts(user_domains, list_type))
    return True
