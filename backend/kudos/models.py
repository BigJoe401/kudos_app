from django.db import models
from django.db.models import Q, F
from django.conf import settings


class Kudos(models.Model):
    """
    Central kudos table. Moderation state is encoded in concrete columns
    rather than an abstract status enum, making it directly queryable.
    """
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_kudos',
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_kudos',
    )
    message = models.CharField(max_length=280)
    created_at = models.DateTimeField(auto_now_add=True)

    # Moderation tracking fields
    is_visible = models.BooleanField(default=True)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='moderated_kudos',
    )
    moderated_at = models.DateTimeField(null=True, blank=True)
    reason_for_moderation = models.TextField(null=True, blank=True)

    # Soft-delete
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                check=~Q(sender=F('recipient')),
                name='chk_no_self_kudos',
            ),
        ]
        indexes = [
            # Feed query: visible, non-deleted entries ordered by created_at
            models.Index(
                fields=['-created_at'],
                name='idx_kudos_feed',
                condition=Q(deleted_at__isnull=True, is_visible=True),
            ),
            # Sender + created_at for rate-limit and duplicate queries
            models.Index(
                fields=['sender', '-created_at'],
                name='idx_kudos_sender_created',
            ),
            # Admin feed: all non-deleted entries
            models.Index(
                fields=['-created_at'],
                name='idx_kudos_admin_feed',
                condition=Q(deleted_at__isnull=True),
            ),
        ]

    def __str__(self):
        return f"Kudos #{self.pk}: {self.sender_id} -> {self.recipient_id}"


class KudosReport(models.Model):
    """
    Tracks user-submitted reports against kudos entries.
    The UNIQUE constraint on (kudos, reporter) enforces one-report-per-user
    at the database level.
    """
    kudos = models.ForeignKey(
        Kudos,
        on_delete=models.CASCADE,
        related_name='reports',
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    reported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('kudos', 'reporter')]
        indexes = [
            models.Index(fields=['kudos'], name='idx_kudos_reports_kudos_id'),
        ]

    def __str__(self):
        return f"Report on Kudos #{self.kudos_id} by user #{self.reporter_id}"


class ProhibitedTerm(models.Model):
    """
    Configurable list of blocked terms and regex patterns.
    Loaded into an in-process cache (refreshed every 60 seconds) to avoid
    a database round-trip on every submission.
    """
    term = models.CharField(max_length=500)
    is_regex = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['is_active'],
                name='idx_prohibited_terms_active',
                condition=Q(is_active=True),
            ),
        ]

    def __str__(self):
        kind = 'regex' if self.is_regex else 'term'
        return f"ProhibitedTerm ({kind}): {self.term[:50]}"


class ProxyRelationship(models.Model):
    """
    Admin-configured pairs of employee accounts where one is considered
    a proxy for the other. The relationship is bidirectional: if A is a
    proxy for B, then B cannot send kudos to A either.
    """
    principal = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name='proxy_principals',
        on_delete=models.CASCADE,
    )
    proxy = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name='proxy_proxies',
        on_delete=models.CASCADE,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name='created_proxy_relationships',
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        unique_together = [('principal', 'proxy')]
        constraints = [
            models.CheckConstraint(
                check=~Q(principal=F('proxy')),
                name='chk_no_self_proxy',
            ),
        ]
        indexes = [
            models.Index(
                fields=['principal', 'proxy'],
                name='idx_proxy_relationships_lookup',
                condition=Q(is_active=True),
            ),
        ]

    def __str__(self):
        return f"ProxyRelationship: {self.principal_id} <-> {self.proxy_id}"


class AbuseSuspensionLog(models.Model):
    """
    Persisted record of coordinated-pattern detections and resulting
    suspensions. Used to check active suspensions before allowing submissions.
    """
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    detected_at = models.DateTimeField(auto_now_add=True)
    suspended_until = models.DateTimeField()
    # Store list of recipient PKs involved in the coordinated pattern
    recipient_ids = models.JSONField()
    is_reviewed = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        related_name='reviewed_suspensions',
        on_delete=models.SET_NULL,
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['sender', '-suspended_until'],
                name='idx_suspension_log_sender',
            ),
        ]

    def __str__(self):
        return f"AbuseSuspensionLog: sender #{self.sender_id} until {self.suspended_until}"


class AdminNotification(models.Model):
    """
    In-application notifications delivered to admin users when a kudos
    reaches the pending-review threshold (5+ reports).
    """
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='admin_notifications',
    )
    kudos = models.ForeignKey(
        Kudos,
        on_delete=models.CASCADE,
    )
    report_count = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['recipient', 'read_at'],
                name='idx_admin_notif_recipient',
                condition=Q(read_at__isnull=True),
            ),
        ]

    def __str__(self):
        return f"AdminNotification: kudos #{self.kudos_id} -> admin #{self.recipient_id}"


class RateLimitEvent(models.Model):
    """
    PostgreSQL fallback table for rate limiting when Redis is unavailable.
    Stores submission timestamps per sender for sliding-window counting.
    """
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['sender', '-occurred_at'],
                name='idx_rle_sender_time',
            ),
        ]

    def __str__(self):
        return f"RateLimitEvent: sender #{self.sender_id} at {self.occurred_at}"
