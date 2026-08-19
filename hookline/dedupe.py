"""Content-hash dedupe for articles. Deliberately 15 lines, not a database.

TheGreatFilter's dedupe.py was considered and rejected as a source to adapt:
it's SQLite-backed and pulls in rapidfuzz for fuzzy title matching, which is
scope this project doesn't need — a plain content hash is sufficient and
keeps the dependency list at six packages.
"""

from __future__ import annotations

import hashlib


def content_hash(title: str, canonical_body: str) -> str:
    payload = f"{title.strip()}\n{canonical_body.strip()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def dedupe(items: list, key) -> list:
    """Keep first occurrence per key(item), preserving input order."""
    seen: set = set()
    out = []
    for item in items:
        k = key(item)
        if k in seen:
            continue
        seen.add(k)
        out.append(item)
    return out
