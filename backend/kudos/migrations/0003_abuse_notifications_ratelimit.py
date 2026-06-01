"""
Migration 0003: Create `abuse_suspension_log`, `admin_notifications`, and
`rate_limit_events` tables.

Covers Task 1.3 — Requirements: 7.1, 7.12, 6.8
"""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('kudos', '0002_reports_terms_proxy'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ------------------------------------------------------------------ #
        # abuse_suspension_log                                                 #
        # ------------------------------------------------------------------ #
        migrations.CreateModel(
            name='AbuseSuspensionLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('detected_at', models.DateTimeField(auto_now_add=True)),
                ('suspended_until', models.DateTimeField()),
                # JSONField stores the list of recipient PKs involved
                ('recipient_ids', models.JSONField()),
                ('is_reviewed', models.BooleanField(default=False)),
                ('reviewed_at', models.DateTimeField(blank=True, null=True)),
                (
                    'sender',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'reviewed_by',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='reviewed_suspensions',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'abstract': False,
            },
        ),
        # Index for active-suspension check: sender + suspended_until DESC
        migrations.AddIndex(
            model_name='abusesuspensionlog',
            index=models.Index(
                fields=['sender', '-suspended_until'],
                name='idx_suspension_log_sender',
            ),
        ),

        # ------------------------------------------------------------------ #
        # admin_notifications                                                  #
        # ------------------------------------------------------------------ #
        migrations.CreateModel(
            name='AdminNotification',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('report_count', models.IntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('read_at', models.DateTimeField(blank=True, null=True)),
                (
                    'recipient',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='admin_notifications',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'kudos',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to='kudos.kudos',
                    ),
                ),
            ],
            options={
                'abstract': False,
            },
        ),
        # Partial index for unread notifications per recipient
        migrations.AddIndex(
            model_name='adminnotification',
            index=models.Index(
                fields=['recipient', 'read_at'],
                name='idx_admin_notifications_recipient',
                condition=models.Q(read_at__isnull=True),
            ),
        ),

        # ------------------------------------------------------------------ #
        # rate_limit_events  (Redis fallback)                                  #
        # ------------------------------------------------------------------ #
        migrations.CreateModel(
            name='RateLimitEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('occurred_at', models.DateTimeField(auto_now_add=True)),
                (
                    'sender',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'abstract': False,
            },
        ),
        # Index for sliding-window count query: sender + occurred_at DESC
        migrations.AddIndex(
            model_name='ratelimitevent',
            index=models.Index(
                fields=['sender', '-occurred_at'],
                name='idx_rle_sender_time',
            ),
        ),
    ]
