"""
Repository layer for the Kudos Feed feature.

Each repository class encapsulates all database queries for a domain area
and is called by the API views. No business-logic decisions are made here —
only data access.
"""

from __future__ import annotations

import re
from typing import Optional

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.db.models import Case, CharField, Count, IntegerField, OuterRef, QuerySet, Subquery, Value, When
from django.db.models import Q
from django.utils import timezone

from .models import AdminNotification, Kudos, KudosReport, ProxyRelationship

User = get_user_model()


# ---------------------------------------------------------------------------
# KudosRepository
# ---------------------------------------------------------------------------

class KudosRepository:
    """All database operations for the Kudos model."""

    @staticmethod
    def normalize_message(message: str) -> str:
        """TRIM + collapse runs of whitespace to a single space."""
        return re.sub(r'\s+', ' ', message.strip())

    @staticmethod
    def insert(sender_id: int, recipient_id: int, message: str) -> Kudos:
        """
        Insert a new kudos. Normalizes the message before saving.
        Returns the newly created Kudos instance.
        """
        normalized = KudosRepository.normalize_message(message)
        return Kudos.objects.create(
            sender_id=sender_id,
            recipient_id=recipient_id,
            message=normalized,
        )

    @staticmethod
    def find_feed(limit: int = 50, before_id: Optional[int] = None) -> QuerySet:
        """
        Public feed: deleted_at IS NULL AND is_visible=True.
        Ordered by created_at DESC, with cursor pagination via before_id.
        Selects related sender and recipient to avoid N+1 queries.
        """
        qs = (
            Kudos.objects
            .filter(deleted_at__isnull=True, is_visible=True)
            .select_related('sender', 'recipient')
            .order_by('-created_at', '-id')
        )
        if before_id is not None:
            qs = qs.filter(id__lt=before_id)
        return qs[:limit]

    @staticmethod
    def find_admin_feed(
        limit: int = 50,
        before_id: Optional[int] = None,
        status_filter: Optional[str] = None,
    ) -> QuerySet:
        """
        Admin feed: deleted_at IS NULL (includes hidden + pending_review).

        Annotates each row with a computed 'status':
          - 'hidden'         if is_visible=False
          - 'pending_review' if report count >= 5
          - 'published'      otherwise

        Supports optional status_filter: 'published' | 'hidden' | 'pending_review'.
        """
        # Subquery: count reports for each kudos
        report_count_subquery = Subquery(
            KudosReport.objects
            .filter(kudos_id=OuterRef('pk'))
            .values('kudos_id')
            .annotate(cnt=Count('id'))
            .values('cnt'),
            output_field=IntegerField(),
        )

        qs = (
            Kudos.objects
            .filter(deleted_at__isnull=True)
            .select_related('sender', 'recipient', 'moderated_by')
            .annotate(
                _report_count=report_count_subquery,
                status=Case(
                    When(is_visible=False, then=Value('hidden')),
                    When(_report_count__gte=5, then=Value('pending_review')),
                    default=Value('published'),
                    output_field=CharField(),
                ),
            )
            .order_by('-created_at', '-id')
        )

        if before_id is not None:
            qs = qs.filter(id__lt=before_id)

        if status_filter is not None:
            qs = qs.filter(status=status_filter)

        return qs[:limit]

    @staticmethod
    def soft_delete(kudos_id: int) -> bool:
        """
        Set deleted_at=NOW(). Returns True if the row was found and updated,
        False if no matching row exists.
        """
        updated = (
            Kudos.objects
            .filter(pk=kudos_id, deleted_at__isnull=True)
            .update(deleted_at=timezone.now())
        )
        return updated > 0

    @staticmethod
    def find_by_id(kudos_id: int) -> Optional[Kudos]:
        """Single row lookup. Returns None if not found."""
        try:
            return Kudos.objects.get(pk=kudos_id)
        except Kudos.DoesNotExist:
            return None

    @staticmethod
    def check_duplicate(
        sender_id: int,
        recipient_id: int,
        normalized_message: str,
    ) -> bool:
        """
        Returns True if an identical kudos (same sender, recipient, normalized
        message) was submitted within the last 5 minutes and is not deleted.
        """
        cutoff = timezone.now() - timezone.timedelta(minutes=5)
        return Kudos.objects.filter(
            sender_id=sender_id,
            recipient_id=recipient_id,
            message=normalized_message,
            created_at__gt=cutoff,
            deleted_at__isnull=True,
        ).exists()

    @staticmethod
    def count_distinct_recipients_in_window(sender_id: int, minutes: int = 10) -> int:
        """
        Count distinct recipient_ids for a sender within the last N minutes.
        Used for coordinated-pattern detection.
        """
        cutoff = timezone.now() - timezone.timedelta(minutes=minutes)
        return (
            Kudos.objects
            .filter(
                sender_id=sender_id,
                created_at__gt=cutoff,
                deleted_at__isnull=True,
            )
            .values('recipient_id')
            .distinct()
            .count()
        )


# ---------------------------------------------------------------------------
# ModerationRepository
# ---------------------------------------------------------------------------

class ModerationRepository:
    """All database operations related to content moderation."""

    @staticmethod
    def hide_kudos(kudos_id: int, admin_id: int, reason: str) -> bool:
        """
        Set is_visible=False, moderated_by=admin_id, moderated_at=NOW(),
        reason_for_moderation=reason.
        Returns True if updated, False if not found.
        """
        updated = (
            Kudos.objects
            .filter(pk=kudos_id, deleted_at__isnull=True)
            .update(
                is_visible=False,
                moderated_by_id=admin_id,
                moderated_at=timezone.now(),
                reason_for_moderation=reason,
            )
        )
        return updated > 0

    @staticmethod
    def insert_report(kudos_id: int, reporter_id: int) -> int:
        """
        Insert into kudos_reports.
        Returns the new total report count for this kudos.
        Raises IntegrityError (unique constraint) if already reported.
        """
        KudosReport.objects.create(kudos_id=kudos_id, reporter_id=reporter_id)
        return KudosReport.objects.filter(kudos_id=kudos_id).count()

    @staticmethod
    def get_report_count(kudos_id: int) -> int:
        """COUNT reports for a kudos."""
        return KudosReport.objects.filter(kudos_id=kudos_id).count()

    @staticmethod
    def notify_admins(kudos_id: int, report_count: int) -> int:
        """
        Query all active is_staff=True users.
        Bulk-insert one AdminNotification per admin.
        Returns the number of notifications created.
        """
        admins = User.objects.filter(is_staff=True, is_active=True)
        notifications = [
            AdminNotification(
                recipient=admin,
                kudos_id=kudos_id,
                report_count=report_count,
            )
            for admin in admins
        ]
        created = AdminNotification.objects.bulk_create(notifications)
        return len(created)


# ---------------------------------------------------------------------------
# EmployeeRepository
# ---------------------------------------------------------------------------

class EmployeeRepository:
    """All database operations for employee/user lookups."""

    @staticmethod
    def find_active_employees(exclude_user_id: Optional[int] = None) -> QuerySet:
        """
        Return all active users (is_active=True).
        Optionally exclude the requesting user (exclude_user_id).
        """
        qs = User.objects.filter(is_active=True)
        if exclude_user_id is not None:
            qs = qs.exclude(pk=exclude_user_id)
        return qs

    @staticmethod
    def find_by_id(user_id: int) -> Optional[User]:
        """Return user if exists and is_active=True, else None."""
        try:
            return User.objects.get(pk=user_id, is_active=True)
        except User.DoesNotExist:
            return None

    @staticmethod
    def check_proxy_relationship(sender_id: int, recipient_id: int) -> bool:
        """
        Bidirectional check: returns True if an active proxy relationship
        exists between sender and recipient in either direction.
        """
        return ProxyRelationship.objects.filter(
            is_active=True,
        ).filter(
            Q(principal_id=sender_id, proxy_id=recipient_id)
            | Q(principal_id=recipient_id, proxy_id=sender_id)
        ).exists()
