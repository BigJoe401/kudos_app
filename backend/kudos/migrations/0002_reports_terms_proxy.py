"""
Migration 0002: Create `kudos_reports`, `prohibited_terms`, and
`proxy_relationships` tables.

Covers Task 1.2 — Requirements: 6.5, 6.7, 7.4, 7.7, 7.13
"""
import django.db.models.deletion
import django.db.models.expressions
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('kudos', '0001_initial'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        # ------------------------------------------------------------------ #
        # kudos_reports                                                        #
        # ------------------------------------------------------------------ #
        migrations.CreateModel(
            name='KudosReport',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('reported_at', models.DateTimeField(auto_now_add=True)),
                (
                    'kudos',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='reports',
                        to='kudos.kudos',
                    ),
                ),
                (
                    'reporter',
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
        # UNIQUE constraint: one report per user per kudos
        migrations.AlterUniqueTogether(
            name='kudosreport',
            unique_together={('kudos', 'reporter')},
        ),
        # Index on kudos_id for fast report-count queries
        migrations.AddIndex(
            model_name='kudosreport',
            index=models.Index(
                fields=['kudos'],
                name='idx_kudos_reports_kudos_id',
            ),
        ),

        # ------------------------------------------------------------------ #
        # prohibited_terms                                                     #
        # ------------------------------------------------------------------ #
        migrations.CreateModel(
            name='ProhibitedTerm',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('term', models.CharField(max_length=500)),
                ('is_regex', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('is_active', models.BooleanField(default=True)),
                (
                    'created_by',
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
        # Partial index: only active terms (used by the in-process cache loader)
        migrations.AddIndex(
            model_name='prohibitedterm',
            index=models.Index(
                fields=['is_active'],
                name='idx_prohibited_terms_active',
                condition=models.Q(is_active=True),
            ),
        ),

        # ------------------------------------------------------------------ #
        # proxy_relationships                                                  #
        # ------------------------------------------------------------------ #
        migrations.CreateModel(
            name='ProxyRelationship',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('is_active', models.BooleanField(default=True)),
                (
                    'principal',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='proxy_principals',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'proxy',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='proxy_proxies',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'created_by',
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='created_proxy_relationships',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                'abstract': False,
            },
        ),
        # UNIQUE constraint: one proxy pair per direction
        migrations.AlterUniqueTogether(
            name='proxyrelationship',
            unique_together={('principal', 'proxy')},
        ),
        # CHECK constraint: no self-proxy
        migrations.AddConstraint(
            model_name='proxyrelationship',
            constraint=models.CheckConstraint(
                check=~models.Q(principal=django.db.models.expressions.F('proxy')),
                name='chk_no_self_proxy',
            ),
        ),
        # Partial index for active proxy lookups (bidirectional check at submission)
        migrations.AddIndex(
            model_name='proxyrelationship',
            index=models.Index(
                fields=['principal', 'proxy'],
                name='idx_proxy_relationships_lookup',
                condition=models.Q(is_active=True),
            ),
        ),
    ]
