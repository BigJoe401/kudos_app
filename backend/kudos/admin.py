from django.contrib import admin

from .models import (
    AbuseSuspensionLog,
    AdminNotification,
    Kudos,
    KudosReport,
    ProhibitedTerm,
    ProxyRelationship,
    RateLimitEvent,
)


@admin.register(Kudos)
class KudosAdmin(admin.ModelAdmin):
    list_display = ('id', 'sender', 'recipient', 'is_visible', 'deleted_at', 'created_at')
    list_filter = ('is_visible',)
    search_fields = ('message', 'sender__username', 'recipient__username')
    readonly_fields = ('created_at', 'moderated_at')


@admin.register(KudosReport)
class KudosReportAdmin(admin.ModelAdmin):
    list_display = ('id', 'kudos', 'reporter', 'reported_at')
    readonly_fields = ('reported_at',)


@admin.register(ProhibitedTerm)
class ProhibitedTermAdmin(admin.ModelAdmin):
    list_display = ('id', 'term', 'is_regex', 'is_active', 'created_by', 'created_at')
    list_filter = ('is_active', 'is_regex')
    readonly_fields = ('created_at',)


@admin.register(ProxyRelationship)
class ProxyRelationshipAdmin(admin.ModelAdmin):
    list_display = ('id', 'principal', 'proxy', 'is_active', 'created_by', 'created_at')
    list_filter = ('is_active',)
    readonly_fields = ('created_at',)


@admin.register(AbuseSuspensionLog)
class AbuseSuspensionLogAdmin(admin.ModelAdmin):
    list_display = ('id', 'sender', 'detected_at', 'suspended_until', 'is_reviewed')
    list_filter = ('is_reviewed',)
    readonly_fields = ('detected_at',)


@admin.register(AdminNotification)
class AdminNotificationAdmin(admin.ModelAdmin):
    list_display = ('id', 'recipient', 'kudos', 'report_count', 'created_at', 'read_at')
    readonly_fields = ('created_at',)


@admin.register(RateLimitEvent)
class RateLimitEventAdmin(admin.ModelAdmin):
    list_display = ('id', 'sender', 'occurred_at')
    readonly_fields = ('occurred_at',)
