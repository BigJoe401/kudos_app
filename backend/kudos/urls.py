"""
URLs for the Kudos Feed feature.
"""

from django.urls import path

from kudos import views

urlpatterns = [
    # Submit a kudos
    path('kudos', views.kudos_submit, name='kudos-submit'),

    # Public feed
    path('kudos/feed', views.kudos_feed, name='kudos-feed'),

    # Admin feed
    path('kudos/feed/admin', views.kudos_admin_feed, name='kudos-admin-feed'),

    # Report a kudos
    path('kudos/<int:kudos_id>/report', views.kudos_report, name='kudos-report'),

    # Moderate (hide) a kudos
    path('kudos/<int:kudos_id>/moderate', views.kudos_moderate, name='kudos-moderate'),

    # Delete a kudos
    path('kudos/<int:kudos_id>', views.kudos_delete, name='kudos-delete'),

    # Active employees list (for recipient selector)
    path('employees/active', views.active_employees, name='employees-active'),
]
