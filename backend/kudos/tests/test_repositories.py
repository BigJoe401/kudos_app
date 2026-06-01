"""
Unit tests for kudos/repositories.py.

Uses pytest-django and factory_boy.
All tests that touch the database are marked with @pytest.mark.django_db.
"""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.utils import timezone

import factory
from factory.django import DjangoModelFactory

from kudos.models import AdminNotification, Kudos, KudosReport, ProxyRelationship
from kudos.repositories import (
    EmployeeRepository,
    KudosRepository,
    ModerationRepository,
)

User = get_user_model()


# ---------------------------------------------------------------------------
# Factories
# ---------------------------------------------------------------------------

class UserFactory(DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.Sequence(lambda n: f"user{n}@example.com")
    first_name = factory.Sequence(lambda n: f"First{n}")
    last_name = factory.Sequence(lambda n: f"Last{n}")
    is_active = True
    is_staff = False


class AdminUserFactory(UserFactory):
    is_staff = True


class KudosFactory(DjangoModelFactory):
    class Meta:
        model = Kudos

    sender = factory.SubFactory(UserFactory)
    recipient = factory.SubFactory(UserFactory)
    message = "Great work!"
    is_visible = True
    deleted_at = None


class KudosReportFactory(DjangoModelFactory):
    class Meta:
        model = KudosReport

    kudos = factory.SubFactory(KudosFactory)
    reporter = factory.SubFactory(UserFactory)


class ProxyRelationshipFactory(DjangoModelFactory):
    class Meta:
        model = ProxyRelationship

    principal = factory.SubFactory(UserFactory)
    proxy = factory.SubFactory(UserFactory)
    created_by = factory.SubFactory(UserFactory)
    is_active = True


# ---------------------------------------------------------------------------
# KudosRepository — normalize_message
# ---------------------------------------------------------------------------

class TestNormalizeMessage:
    """normalize_message is pure; no DB needed."""

    def test_strips_leading_and_trailing_whitespace(self):
        assert KudosRepository.normalize_message("  hello  ") == "hello"

    def test_collapses_internal_spaces(self):
        assert KudosRepository.normalize_message("hello   world") == "hello world"

    def test_collapses_tabs_and_newlines(self):
        assert KudosRepository.normalize_message("hello\t\nworld") == "hello world"

    def test_mixed_whitespace(self):
        assert KudosRepository.normalize_message("  foo  \t bar \n baz  ") == "foo bar baz"

    def test_single_word_unchanged(self):
        assert KudosRepository.normalize_message("hello") == "hello"

    def test_empty_string_returns_empty(self):
        assert KudosRepository.normalize_message("") == ""

    def test_only_whitespace_returns_empty(self):
        assert KudosRepository.normalize_message("   \t\n  ") == ""

    def test_already_normalized_unchanged(self):
        assert KudosRepository.normalize_message("hello world") == "hello world"


# ---------------------------------------------------------------------------
# KudosRepository — insert
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestKudosInsert:
    def test_creates_row_with_correct_fields(self):
        sender = UserFactory()
        recipient = UserFactory()
        kudos = KudosRepository.insert(sender.id, recipient.id, "  Great job!  ")

        assert kudos.pk is not None
        assert kudos.sender_id == sender.id
        assert kudos.recipient_id == recipient.id
        # Message should be normalized
        assert kudos.message == "Great job!"

    def test_normalizes_message_on_insert(self):
        sender = UserFactory()
        recipient = UserFactory()
        kudos = KudosRepository.insert(sender.id, recipient.id, "  hello   world  ")
        assert kudos.message == "hello world"

    def test_created_at_is_set(self):
        sender = UserFactory()
        recipient = UserFactory()
        before = timezone.now()
        kudos = KudosRepository.insert(sender.id, recipient.id, "Nice work")
        after = timezone.now()
        assert before <= kudos.created_at <= after

    def test_defaults_to_visible_and_not_deleted(self):
        sender = UserFactory()
        recipient = UserFactory()
        kudos = KudosRepository.insert(sender.id, recipient.id, "Well done")
        assert kudos.is_visible is True
        assert kudos.deleted_at is None


# ---------------------------------------------------------------------------
# KudosRepository — find_feed
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFindFeed:
    def test_returns_visible_non_deleted_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        feed = list(KudosRepository.find_feed())
        assert k in feed

    def test_excludes_hidden_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        hidden = KudosFactory(sender=sender, recipient=recipient, is_visible=False)
        feed = list(KudosRepository.find_feed())
        assert hidden not in feed

    def test_excludes_deleted_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        deleted = KudosFactory(
            sender=sender, recipient=recipient, deleted_at=timezone.now()
        )
        feed = list(KudosRepository.find_feed())
        assert deleted not in feed

    def test_excludes_hidden_and_deleted(self):
        sender = UserFactory()
        recipient = UserFactory()
        hidden_deleted = KudosFactory(
            sender=sender,
            recipient=recipient,
            is_visible=False,
            deleted_at=timezone.now(),
        )
        feed = list(KudosRepository.find_feed())
        assert hidden_deleted not in feed

    def test_respects_limit(self):
        sender = UserFactory()
        recipient = UserFactory()
        for _ in range(5):
            KudosFactory(sender=sender, recipient=recipient)
        feed = list(KudosRepository.find_feed(limit=3))
        assert len(feed) == 3

    def test_cursor_pagination_before_id(self):
        sender = UserFactory()
        recipient = UserFactory()
        k1 = KudosFactory(sender=sender, recipient=recipient)
        k2 = KudosFactory(sender=sender, recipient=recipient)
        k3 = KudosFactory(sender=sender, recipient=recipient)
        # before_id=k3.id should return k1 and k2 (ids < k3.id)
        feed = list(KudosRepository.find_feed(before_id=k3.id))
        ids = [k.id for k in feed]
        assert k3.id not in ids
        assert k1.id in ids
        assert k2.id in ids

    def test_ordered_reverse_chronological(self):
        sender = UserFactory()
        recipient = UserFactory()
        k1 = KudosFactory(sender=sender, recipient=recipient)
        k2 = KudosFactory(sender=sender, recipient=recipient)
        k3 = KudosFactory(sender=sender, recipient=recipient)
        feed = list(KudosRepository.find_feed())
        # Most recent first
        feed_ids = [k.id for k in feed]
        assert feed_ids.index(k3.id) < feed_ids.index(k2.id) < feed_ids.index(k1.id)


# ---------------------------------------------------------------------------
# KudosRepository — find_admin_feed
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFindAdminFeed:
    def test_includes_visible_kudos_as_published(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        feed = list(KudosRepository.find_admin_feed())
        ids = [item.id for item in feed]
        assert k.id in ids
        entry = next(item for item in feed if item.id == k.id)
        assert entry.status == 'published'

    def test_includes_hidden_kudos_with_hidden_status(self):
        sender = UserFactory()
        recipient = UserFactory()
        admin = AdminUserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, is_visible=False)
        feed = list(KudosRepository.find_admin_feed())
        entry = next((item for item in feed if item.id == k.id), None)
        assert entry is not None
        assert entry.status == 'hidden'

    def test_excludes_deleted_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        deleted = KudosFactory(
            sender=sender, recipient=recipient, deleted_at=timezone.now()
        )
        feed = list(KudosRepository.find_admin_feed())
        ids = [item.id for item in feed]
        assert deleted.id not in ids

    def test_pending_review_status_when_5_reports(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        reporters = [UserFactory() for _ in range(5)]
        for reporter in reporters:
            KudosReportFactory(kudos=k, reporter=reporter)

        feed = list(KudosRepository.find_admin_feed())
        entry = next((item for item in feed if item.id == k.id), None)
        assert entry is not None
        assert entry.status == 'pending_review'

    def test_published_status_with_fewer_than_5_reports(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        for _ in range(4):
            KudosReportFactory(kudos=k, reporter=UserFactory())

        feed = list(KudosRepository.find_admin_feed())
        entry = next((item for item in feed if item.id == k.id), None)
        assert entry is not None
        assert entry.status == 'published'

    def test_status_filter_hidden(self):
        sender = UserFactory()
        recipient = UserFactory()
        visible = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        hidden = KudosFactory(sender=sender, recipient=recipient, is_visible=False)
        feed = list(KudosRepository.find_admin_feed(status_filter='hidden'))
        ids = [item.id for item in feed]
        assert hidden.id in ids
        assert visible.id not in ids

    def test_status_filter_published(self):
        sender = UserFactory()
        recipient = UserFactory()
        visible = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        hidden = KudosFactory(sender=sender, recipient=recipient, is_visible=False)
        feed = list(KudosRepository.find_admin_feed(status_filter='published'))
        ids = [item.id for item in feed]
        assert visible.id in ids
        assert hidden.id not in ids

    def test_status_filter_pending_review(self):
        sender = UserFactory()
        recipient = UserFactory()
        k_pending = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        k_normal = KudosFactory(sender=sender, recipient=recipient, is_visible=True)
        for _ in range(5):
            KudosReportFactory(kudos=k_pending, reporter=UserFactory())

        feed = list(KudosRepository.find_admin_feed(status_filter='pending_review'))
        ids = [item.id for item in feed]
        assert k_pending.id in ids
        assert k_normal.id not in ids


# ---------------------------------------------------------------------------
# KudosRepository — check_duplicate
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCheckDuplicate:
    def test_returns_true_for_identical_recent_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        msg = "Great work"
        KudosFactory(sender=sender, recipient=recipient, message=msg)
        assert KudosRepository.check_duplicate(sender.id, recipient.id, msg) is True

    def test_returns_false_when_no_matching_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        assert KudosRepository.check_duplicate(sender.id, recipient.id, "Hello") is False

    def test_returns_false_for_different_recipient(self):
        sender = UserFactory()
        recipient1 = UserFactory()
        recipient2 = UserFactory()
        msg = "Great work"
        KudosFactory(sender=sender, recipient=recipient1, message=msg)
        assert KudosRepository.check_duplicate(sender.id, recipient2.id, msg) is False

    def test_returns_false_for_different_message(self):
        sender = UserFactory()
        recipient = UserFactory()
        KudosFactory(sender=sender, recipient=recipient, message="Great work")
        assert KudosRepository.check_duplicate(sender.id, recipient.id, "Different message") is False

    def test_returns_false_for_old_kudos_outside_window(self):
        sender = UserFactory()
        recipient = UserFactory()
        msg = "Great work"
        # Create a kudos with created_at 6 minutes ago
        old_time = timezone.now() - timezone.timedelta(minutes=6)
        k = KudosFactory(sender=sender, recipient=recipient, message=msg)
        Kudos.objects.filter(pk=k.pk).update(created_at=old_time)
        assert KudosRepository.check_duplicate(sender.id, recipient.id, msg) is False

    def test_returns_false_for_deleted_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        msg = "Great work"
        KudosFactory(
            sender=sender, recipient=recipient, message=msg, deleted_at=timezone.now()
        )
        assert KudosRepository.check_duplicate(sender.id, recipient.id, msg) is False


# ---------------------------------------------------------------------------
# KudosRepository — soft_delete
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestSoftDelete:
    def test_sets_deleted_at(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        result = KudosRepository.soft_delete(k.id)
        assert result is True
        k.refresh_from_db()
        assert k.deleted_at is not None

    def test_returns_false_for_nonexistent_id(self):
        result = KudosRepository.soft_delete(999999)
        assert result is False

    def test_returns_false_for_already_deleted(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, deleted_at=timezone.now())
        result = KudosRepository.soft_delete(k.id)
        assert result is False


# ---------------------------------------------------------------------------
# KudosRepository — find_by_id
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFindById:
    def test_returns_kudos_for_valid_id(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        result = KudosRepository.find_by_id(k.id)
        assert result is not None
        assert result.id == k.id

    def test_returns_none_for_nonexistent_id(self):
        result = KudosRepository.find_by_id(999999)
        assert result is None


# ---------------------------------------------------------------------------
# KudosRepository — count_distinct_recipients_in_window
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCountDistinctRecipientsInWindow:
    def test_counts_distinct_recipients(self):
        sender = UserFactory()
        r1 = UserFactory()
        r2 = UserFactory()
        r3 = UserFactory()
        KudosFactory(sender=sender, recipient=r1)
        KudosFactory(sender=sender, recipient=r2)
        KudosFactory(sender=sender, recipient=r3)
        count = KudosRepository.count_distinct_recipients_in_window(sender.id, minutes=10)
        assert count == 3

    def test_does_not_double_count_same_recipient(self):
        sender = UserFactory()
        recipient = UserFactory()
        KudosFactory(sender=sender, recipient=recipient)
        KudosFactory(sender=sender, recipient=recipient)
        count = KudosRepository.count_distinct_recipients_in_window(sender.id, minutes=10)
        assert count == 1

    def test_excludes_kudos_outside_window(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        old_time = timezone.now() - timezone.timedelta(minutes=15)
        Kudos.objects.filter(pk=k.pk).update(created_at=old_time)
        count = KudosRepository.count_distinct_recipients_in_window(sender.id, minutes=10)
        assert count == 0

    def test_excludes_deleted_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        KudosFactory(sender=sender, recipient=recipient, deleted_at=timezone.now())
        count = KudosRepository.count_distinct_recipients_in_window(sender.id, minutes=10)
        assert count == 0

    def test_returns_zero_for_no_kudos(self):
        sender = UserFactory()
        count = KudosRepository.count_distinct_recipients_in_window(sender.id, minutes=10)
        assert count == 0


# ---------------------------------------------------------------------------
# ModerationRepository — hide_kudos
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestHideKudos:
    def test_sets_all_four_moderation_fields(self):
        sender = UserFactory()
        recipient = UserFactory()
        admin = AdminUserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)

        before = timezone.now()
        result = ModerationRepository.hide_kudos(k.id, admin.id, "Inappropriate content")
        after = timezone.now()

        assert result is True
        k.refresh_from_db()
        assert k.is_visible is False
        assert k.moderated_by_id == admin.id
        assert k.reason_for_moderation == "Inappropriate content"
        assert k.moderated_at is not None
        assert before <= k.moderated_at <= after

    def test_returns_false_for_nonexistent_kudos(self):
        admin = AdminUserFactory()
        result = ModerationRepository.hide_kudos(999999, admin.id, "reason")
        assert result is False

    def test_returns_false_for_deleted_kudos(self):
        sender = UserFactory()
        recipient = UserFactory()
        admin = AdminUserFactory()
        k = KudosFactory(sender=sender, recipient=recipient, deleted_at=timezone.now())
        result = ModerationRepository.hide_kudos(k.id, admin.id, "reason")
        assert result is False


# ---------------------------------------------------------------------------
# ModerationRepository — insert_report
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestInsertReport:
    def test_returns_correct_count_after_first_report(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        reporter = UserFactory()
        count = ModerationRepository.insert_report(k.id, reporter.id)
        assert count == 1

    def test_returns_correct_count_after_multiple_reports(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        for _ in range(3):
            reporter = UserFactory()
            ModerationRepository.insert_report(k.id, reporter.id)
        reporter4 = UserFactory()
        count = ModerationRepository.insert_report(k.id, reporter4.id)
        assert count == 4

    def test_raises_integrity_error_on_duplicate_report(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        reporter = UserFactory()
        ModerationRepository.insert_report(k.id, reporter.id)
        with pytest.raises(IntegrityError):
            ModerationRepository.insert_report(k.id, reporter.id)


# ---------------------------------------------------------------------------
# ModerationRepository — get_report_count
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestGetReportCount:
    def test_returns_zero_for_no_reports(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        assert ModerationRepository.get_report_count(k.id) == 0

    def test_returns_correct_count(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        for _ in range(3):
            KudosReportFactory(kudos=k, reporter=UserFactory())
        assert ModerationRepository.get_report_count(k.id) == 3


# ---------------------------------------------------------------------------
# ModerationRepository — notify_admins
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestNotifyAdmins:
    def test_creates_one_notification_per_admin(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        admin1 = AdminUserFactory()
        admin2 = AdminUserFactory()
        admin3 = AdminUserFactory()

        count = ModerationRepository.notify_admins(k.id, report_count=5)
        assert count == 3

        notifications = AdminNotification.objects.filter(kudos=k)
        assert notifications.count() == 3
        notified_ids = set(notifications.values_list('recipient_id', flat=True))
        assert notified_ids == {admin1.id, admin2.id, admin3.id}

    def test_does_not_notify_inactive_admins(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        AdminUserFactory(is_active=False)  # inactive admin — should be skipped
        active_admin = AdminUserFactory(is_active=True)

        count = ModerationRepository.notify_admins(k.id, report_count=5)
        assert count == 1
        notified_ids = list(
            AdminNotification.objects.filter(kudos=k).values_list('recipient_id', flat=True)
        )
        assert notified_ids == [active_admin.id]

    def test_does_not_notify_non_staff_users(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        UserFactory(is_staff=False)  # regular user — should be skipped
        admin = AdminUserFactory()

        count = ModerationRepository.notify_admins(k.id, report_count=5)
        assert count == 1

    def test_returns_zero_when_no_admins(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        count = ModerationRepository.notify_admins(k.id, report_count=5)
        assert count == 0

    def test_notification_has_correct_report_count(self):
        sender = UserFactory()
        recipient = UserFactory()
        k = KudosFactory(sender=sender, recipient=recipient)
        AdminUserFactory()
        ModerationRepository.notify_admins(k.id, report_count=7)
        notif = AdminNotification.objects.get(kudos=k)
        assert notif.report_count == 7


# ---------------------------------------------------------------------------
# EmployeeRepository — find_active_employees
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestFindActiveEmployees:
    def test_returns_active_users(self):
        active = UserFactory(is_active=True)
        result = list(EmployeeRepository.find_active_employees())
        assert active in result

    def test_excludes_inactive_users(self):
        inactive = UserFactory(is_active=False)
        result = list(EmployeeRepository.find_active_employees())
        assert inactive not in result

    def test_excludes_requesting_user_when_specified(self):
        requester = UserFactory(is_active=True)
        colleague = UserFactory(is_active=True)
        result = list(EmployeeRepository.find_active_employees(exclude_user_id=requester.id))
        assert requester not in result
        assert colleague in result

    def test_includes_all_active_when_no_exclusion(self):
        u1 = UserFactory(is_active=True)
        u2 = UserFactory(is_active=True)
        result = list(EmployeeRepository.find_active_employees())
        assert u1 in result
        assert u2 in result

    def test_excludes_inactive_and_requesting_user(self):
        requester = UserFactory(is_active=True)
        inactive = UserFactory(is_active=False)
        colleague = UserFactory(is_active=True)
        result = list(EmployeeRepository.find_active_employees(exclude_user_id=requester.id))
        assert requester not in result
        assert inactive not in result
        assert colleague in result


# ---------------------------------------------------------------------------
# EmployeeRepository — find_by_id
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestEmployeeFindById:
    def test_returns_active_user(self):
        user = UserFactory(is_active=True)
        result = EmployeeRepository.find_by_id(user.id)
        assert result is not None
        assert result.id == user.id

    def test_returns_none_for_inactive_user(self):
        user = UserFactory(is_active=False)
        result = EmployeeRepository.find_by_id(user.id)
        assert result is None

    def test_returns_none_for_nonexistent_id(self):
        result = EmployeeRepository.find_by_id(999999)
        assert result is None


# ---------------------------------------------------------------------------
# EmployeeRepository — check_proxy_relationship
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCheckProxyRelationship:
    def test_returns_true_for_direct_relationship(self):
        principal = UserFactory()
        proxy = UserFactory()
        creator = UserFactory()
        ProxyRelationshipFactory(principal=principal, proxy=proxy, created_by=creator)
        assert EmployeeRepository.check_proxy_relationship(principal.id, proxy.id) is True

    def test_returns_true_for_reverse_relationship(self):
        """Bidirectional: proxy sending to principal is also blocked."""
        principal = UserFactory()
        proxy = UserFactory()
        creator = UserFactory()
        ProxyRelationshipFactory(principal=principal, proxy=proxy, created_by=creator)
        assert EmployeeRepository.check_proxy_relationship(proxy.id, principal.id) is True

    def test_returns_false_when_no_relationship(self):
        u1 = UserFactory()
        u2 = UserFactory()
        assert EmployeeRepository.check_proxy_relationship(u1.id, u2.id) is False

    def test_returns_false_for_inactive_relationship(self):
        principal = UserFactory()
        proxy = UserFactory()
        creator = UserFactory()
        ProxyRelationshipFactory(
            principal=principal, proxy=proxy, created_by=creator, is_active=False
        )
        assert EmployeeRepository.check_proxy_relationship(principal.id, proxy.id) is False

    def test_returns_false_for_unrelated_users(self):
        u1 = UserFactory()
        u2 = UserFactory()
        u3 = UserFactory()
        u4 = UserFactory()
        creator = UserFactory()
        # Create a relationship between u3 and u4 — should not affect u1/u2
        ProxyRelationshipFactory(principal=u3, proxy=u4, created_by=creator)
        assert EmployeeRepository.check_proxy_relationship(u1.id, u2.id) is False
