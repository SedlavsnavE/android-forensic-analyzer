"""Serialización JSON canónica: misma entrada ⇒ mismos bytes en Windows y Linux."""

import json
from typing import Any


def canonical_json(obj: Any) -> bytes:
    """JSON con claves ordenadas, sin espacios y en UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )
