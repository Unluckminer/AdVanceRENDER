def ser(r):
    """Record -> JSON-sicheres dict (grosse Discord-IDs als String)."""
    d = dict(r)
    for k, v in d.items():
        if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 2**53 - 1: d[k] = str(v)
    d.pop("token_hash", None); d.pop("csrf", None)
    return d
