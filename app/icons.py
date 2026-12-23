"""selfh.st Icons – Anbindung an das Icon-Pack von https://selfh.st/icons/.

Zwei Bausteine:

- ``slug_index()``: Liste aller bekannten Icon-Slugs (aus der
  konsolidierten JSON-Datei des Projekts), einmal geladen und
  stündlich aktualisiert – für die Autocomplete im Admin-Formular.
- ``fetch_icon_svg(slug)``: lädt ein Icon-SVG über den CDN-Proxy mit
  lokalem Speicher-Cache.
"""

import re
import time

import httpx

ICONS_JSON_URL = "https://raw.githubusercontent.com/selfhst/icons/main/index-consolidated.json"
ICON_SVG_URL = "https://raw.githubusercontent.com/selfhst/icons/main/svg/{slug}.svg"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

_slug_cache: list[str] = []
_slug_cache_ts: float = 0.0
_SLUG_CACHE_TTL = 3600.0  # 1 Stunde

# Einfacher In-Memory-Cache für geladene SVGs: slug -> (ts, content)
_svg_cache: dict[str, tuple[float, bytes]] = {}
_SVG_CACHE_TTL = 86400.0  # 1 Tag
_SVG_CACHE_MAX = 512


def valid_slug(slug: str) -> bool:
    """Prüft, ob der Slug ein zulässiger Dateiname ist (kein Path-Traversal)."""
    return bool(SLUG_RE.match(slug))


def slug_index() -> list[str]:
    """Alle bekannten selfh.st-Slugs; bei Netzwerkfehler letzte bekannte Liste."""
    global _slug_cache, _slug_cache_ts
    now = time.monotonic()
    if _slug_cache and now - _slug_cache_ts < _SLUG_CACHE_TTL:
        return _slug_cache
    try:
        resp = httpx.get(ICONS_JSON_URL, timeout=10.0, follow_redirects=True)
        resp.raise_for_status()
        slugs = sorted({row[1] for row in resp.json() if len(row) > 1})
        if slugs:
            _slug_cache, _slug_cache_ts = slugs, now
    except Exception:
        pass  # Fallback auf (ggf. leere) bisherige Liste
    return _slug_cache


def fetch_icon_svg(slug: str) -> bytes | None:
    """Icon-SVG für den Slug laden (gecacht). ``None`` wenn nicht gefunden."""
    if not valid_slug(slug):
        return None
    now = time.monotonic()
    cached = _svg_cache.get(slug)
    if cached and now - cached[0] < _SVG_CACHE_TTL:
        return cached[1]
    try:
        resp = httpx.get(ICON_SVG_URL.format(slug=slug), timeout=10.0, follow_redirects=True)
    except Exception:
        return None
    if resp.status_code != 200:
        return None
    content = resp.content
    if len(_svg_cache) >= _SVG_CACHE_MAX:  # einfachster Eviction: ältesten werfen
        oldest = min(_svg_cache, key=lambda s: _svg_cache[s][0])
        del _svg_cache[oldest]
    _svg_cache[slug] = (now, content)
    return content
