"""
Rate limiter: 10 submissions per user per rolling 60-minute window.
Primary: Redis sorted-set sliding window.
Fallback: PostgreSQL rate_limit_events table (when Redis is unavailable).
"""
import time
import logging
from typing import Tuple

import redis
from django.conf import settings
from django.utils import timezone

from kudos.models import RateLimitEvent

logger = logging.getLogger(__name__)

RATE_LIMIT = 10          # max submissions
WINDOW_SECONDS = 3600    # 60 minutes


def _get_redis_client():
    """Return a Redis client, or None if connection fails."""
    try:
        client = redis.Redis.from_url(
            getattr(settings, 'REDIS_URL', 'redis://localhost:6379/0'),
            socket_connect_timeout=1,
            socket_timeout=1,
        )
        # Ping to verify the connection is actually alive
        client.ping()
        return client
    except Exception as exc:
        logger.warning("Redis unavailable, falling back to DB rate limiter: %s", exc)
        return None


def check_and_record(sender_id: int) -> Tuple[bool, int]:
    """
    Check rate limit and record the submission attempt.
    Returns (allowed: bool, retry_after_seconds: int).
    retry_after_seconds is 0 when allowed=True.

    Uses Redis sliding window. Falls back to DB if Redis unavailable.
    """
    client = _get_redis_client()
    if client is not None:
        try:
            return _check_redis(client, sender_id)
        except Exception as exc:
            logger.warning(
                "Redis error during rate-limit check, falling back to DB: %s", exc
            )
    return _check_db(sender_id)


def _check_redis(client, sender_id: int) -> Tuple[bool, int]:
    """Redis sliding-window implementation."""
    key = f"rate_limit:{sender_id}"
    now_ms = int(time.time() * 1000)
    window_start_ms = now_ms - (WINDOW_SECONDS * 1000)

    pipe = client.pipeline()
    pipe.zremrangebyscore(key, 0, window_start_ms)
    pipe.zcard(key)
    pipe.execute()

    # Re-check count after cleanup
    count = client.zcard(key)
    if count >= RATE_LIMIT:
        # Get oldest entry to compute retry_after
        oldest = client.zrange(key, 0, 0, withscores=True)
        if oldest:
            oldest_ms = int(oldest[0][1])
            retry_after = max(1, WINDOW_SECONDS - ((now_ms - oldest_ms) // 1000))
        else:
            retry_after = WINDOW_SECONDS
        return False, retry_after

    # Record this submission
    client.zadd(key, {str(now_ms): now_ms})
    client.expire(key, WINDOW_SECONDS)
    return True, 0


def _check_db(sender_id: int) -> Tuple[bool, int]:
    """PostgreSQL fallback implementation."""
    cutoff = timezone.now() - timezone.timedelta(seconds=WINDOW_SECONDS)
    count = RateLimitEvent.objects.filter(
        sender_id=sender_id,
        occurred_at__gt=cutoff,
    ).count()

    if count >= RATE_LIMIT:
        # Find oldest event to compute retry_after
        oldest = RateLimitEvent.objects.filter(
            sender_id=sender_id,
            occurred_at__gt=cutoff,
        ).order_by('occurred_at').first()
        if oldest:
            elapsed = (timezone.now() - oldest.occurred_at).total_seconds()
            retry_after = max(1, int(WINDOW_SECONDS - elapsed))
        else:
            retry_after = WINDOW_SECONDS
        return False, retry_after

    RateLimitEvent.objects.create(sender_id=sender_id)
    return True, 0
