"""Dictionary merge shared by the resume builder and the pack loader."""
from __future__ import annotations

import copy


def deep_merge(base, overlay):
    """Overlay wins. Dicts merge recursively; lists and scalars replace."""
    if isinstance(base, dict) and isinstance(overlay, dict):
        out = copy.deepcopy(base)
        for k, v in overlay.items():
            out[k] = deep_merge(out[k], v) if k in out else copy.deepcopy(v)
        return out
    return copy.deepcopy(overlay)
