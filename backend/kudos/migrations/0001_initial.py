"""
Migration 0001: Create the `kudos` table.

Covers Task 1.1 — Requirements: 3.1, 6.1, 6.2
"""
import django.db.models.deletion
import django.db.models.expressions
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Kudos',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('message', models.CharField(max_length=280)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('is_visible', models.BooleanField(default=True)),
                ('moderated_at', models.DateTimeField(blank=True, null=True)),
                ('reason_for_moderation', models.TextField(blank=True, null=True)),
                ('deleted_at', models.DateTimeField(blank=True, null=True)),
                (
                    'sender',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='sent_kudos',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'recipient',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='received_kudos',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'moderated_by',
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='moderated_kudos',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'abstract': False,
            },
        ),
        # CHECK constraint: sender cannot equal recipient
        migrations.AddConstraint(
            model_name='kudos',
            constraint=models.CheckConstraint(
                check=~models.Q(sender=django.db.models.expressions.F('recipient')),
                name='chk_no_self_kudos',
            ),
        ),
        # Partial index for public feed: visible, non-deleted entries
        migrations.AddIndex(
            model_name='kudos',
            index=models.Index(
                fields=['-created_at'],
                name='idx_kudos_feed',
                condition=models.Q(deleted_at__isnull=True, is_visible=True),
            ),
        ),
        # Index for sender-based queries (rate limit, duplicate detection)
        migrations.AddIndex(
            model_name='kudos',
            index=models.Index(
                fields=['sender', '-created_at'],
                name='idx_kudos_sender_created',
            ),
        ),
        # Partial index for admin feed: all non-deleted entries
        migrations.AddIndex(
            model_name='kudos',
            index=models.Index(
                fields=['-created_at'],
                name='idx_kudos_admin_feed',
                condition=models.Q(deleted_at__isnull=True),
            ),
        ),
    ]
