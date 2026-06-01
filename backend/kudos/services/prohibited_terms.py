"""
Prohibited terms checker.
Loads active terms from DB into an in-process cache every 60 seconds.
Regex patterns are compiled once at cache load time.
"""
import re
import threading
import time
import logging
from typing import List, Tuple

from kudos.models import ProhibitedTerm

logger = logging.getLogger(__name__)

_cache_lock = threading.Lock()
_cache: List[Tuple[str, bool]] = []   # (term_or_pattern, is_regex)
_compiled_regexes: List[re.Pattern] = []
_last_loaded: float = 0.0
CACHE_TTL = 60  # seconds


def _load_cache():
    """Load active terms from DB and compile regexes."""
    global _cache, _compiled_regexes, _last_loaded

    try:
        terms = list(
            ProhibitedTerm.objects.filter(is_active=True).values_list('term', 'is_regex')
        )
    except Exception as exc:
        logger.error("Failed to load prohibited terms from DB: %s", exc)
        return

    compiled: List[re.Pattern] = []
    for term, is_regex in terms:
        if is_regex:
            try:
                compiled.append(re.compile(term, re.IGNORECASE))
            except re.error as exc:
                logger.warning("Invalid regex in prohibited_terms (term=%r): %s", term, exc)
                compiled.append(None)
        else:
            compiled.append(None)

    with _cache_lock:
        _cache = terms
        _compiled_regexes = compiled
        _last_loaded = time.monotonic()


def _ensure_fresh():
    """Reload cache if TTL has expired."""
    if time.monotonic() - _last_loaded >= CACHE_TTL:
        _load_cache()


def check_message(message: str) -> bool:
    """
    Returns True if the message contains a prohibited term or matches a
    prohibited pattern.  Normalizes message to lowercase before checking.
    """
    _ensure_fresh()

    normalized = message.lower()

    with _cache_lock:
        cache_snapshot = list(_cache)
        regex_snapshot = list(_compiled_regexes)

    for i, (term, is_regex) in enumerate(cache_snapshot):
        if is_regex:
            pattern = regex_snapshot[i]
            if pattern is not None and pattern.search(normalized):
                return True
        else:
            if term.lower() in normalized:
                return True

    return False
