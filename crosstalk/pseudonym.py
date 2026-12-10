"""Uploader names never leave an adapter. Each becomes a 12-character key, so rows can say "same uploader".

The key can be recomputed from the public metadata files. It keeps names out of the store, the logs and the
page; it does not make them secret.
"""
import hashlib

_PREFIX = "crosstalk-v1:"


def uploader_key(name: str | None) -> str:
    """12 lowercase hex characters for a non-empty name, and "" when there is no name."""
    if not name:
        return ""
    return hashlib.sha256((_PREFIX + name.lower()).encode("utf-8")).hexdigest()[:12]
