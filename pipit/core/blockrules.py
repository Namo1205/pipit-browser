"""Turn domain lists into WebKit content-filter rules."""

import hashlib
import json
import re

MAX_DOMAINS = 50000
_DOMAIN = re.compile(r"^(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+"
                     r"[a-z][a-z0-9-]{1,62}$")


def parse(text):
    """Read a plain domain list, a hosts file, or simple `||domain^` rules."""
    domains = set()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip().lower()
        if not line or line.startswith("!"):
            continue
        parts = line.split()
        if parts[0] in ("0.0.0.0", "127.0.0.1", "::1", "::"):
            parts = parts[1:]
        for part in parts:
            if part.startswith("||") and part.endswith("^"):
                part = part[2:-1]
            if _DOMAIN.match(part):
                domains.add(part)
    return domains


def reduce(domains):
    """Drop subdomains already covered by a listed parent; sort; cap."""
    domains = set(domains)
    kept = []
    for domain in domains:
        labels = domain.split(".")
        parents = (".".join(labels[i:]) for i in range(1, len(labels) - 1))
        if not any(parent in domains for parent in parents):
            kept.append(domain)
    return sorted(kept)[:MAX_DOMAINS]


def to_json(domains):
    """Block each domain and its subdomains when loaded by another site."""
    return json.dumps([
        {"trigger": {"url-filter": r"^[^:]+://+([^:/]+\.)?" + re.escape(domain) + "[:/]",
                     "load-type": ["third-party"]},
         "action": {"type": "block"}}
        for domain in domains
    ])


def identifier(rules):
    return "blocklist-" + hashlib.sha256(rules.encode()).hexdigest()[:16]
