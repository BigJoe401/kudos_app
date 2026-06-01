"""
Abuse prevention service: coordinates all abuse checks for a submission.
"""
from typing import Optional, Tuple
import datetime

from django.utils import timezone

from kudos.models import AbuseSuspensionLog
from kudos.repositories import KudosRepository

COORDINATED_THRESHOLD = 5   # distinct recipients in window
COORDINATED_WINDOW_MINUTES = 10
SUSPENSION_MINUTES = 60


def check_active_suspension(sender_id: int) -> Tuple[bool, Optional[datetime.datetime]]:
    """
    Returns (is_suspended: bool, suspended_until: datetime | None).
    Checks whether the sender currently has an active suspension.
    """
    now = timezone.now()
    log_entry = (
        AbuseSuspensionLog.objects
        .filter(sender_id=sender_id, suspended_until__gt=now)
        .order_by('-suspended_until')
        .first()
    )
    if log_entry is not None:
        return True, log_entry.suspended_until
    return False, None


def check_and_record_coordinated_pattern(
    sender_id: int,
    new_recipient_id: int,
) -> Tuple[bool, int]:
    """
    Check if adding this submission would trigger coordinated-pattern detection.
    If triggered: insert AbuseSuspensionLog and return (True, retry_after_seconds).
    Otherwise: return (False, 0).

    The threshold is COORDINATED_THRESHOLD distinct recipients within
    COORDINATED_WINDOW_MINUTES minutes.  We count existing distinct recipients
    in the window; if adding the new one would reach the threshold, we trigger.
    """
    existing_count = KudosRepository.count_distinct_recipients_in_window(
        sender_id, minutes=COORDINATED_WINDOW_MINUTES
    )

    # Collect the recipient IDs already in the window so we can store them
    from django.utils import timezone as tz
    cutoff = tz.now() - tz.timedelta(minutes=COORDINATED_WINDOW_MINUTES)

    from kudos.models import Kudos
    existing_recipient_ids = list(
        Kudos.objects
        .filter(
            sender_id=sender_id,
            created_at__gt=cutoff,
            deleted_at__isnull=True,
        )
        .values_list('recipient_id', flat=True)
        .distinct()
    )

    # Check whether the new recipient is already counted
    if new_recipient_id in existing_recipient_ids:
        # Not a new distinct recipient — no threshold change
        return False, 0

    # Adding new_recipient_id would bring the distinct count to existing_count + 1
    if existing_count + 1 >= COORDINATED_THRESHOLD:
        now = timezone.now()
        suspended_until = now + timezone.timedelta(minutes=SUSPENSION_MINUTES)
        all_recipient_ids = existing_recipient_ids + [new_recipient_id]

        AbuseSuspensionLog.objects.create(
            sender_id=sender_id,
            suspended_until=suspended_until,
            recipient_ids=all_recipient_ids,
        )

        retry_after = SUSPENSION_MINUTES * 60
        return True, retry_after

    return False, 0
