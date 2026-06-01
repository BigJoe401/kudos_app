"""
Serializers for the Kudos Feed API.
"""

from rest_framework import serializers


class KudosSubmitSerializer(serializers.Serializer):
    """
    Validates the POST /kudos request body.
    Fields: recipient_id (int, required), message (str, required, max_length=280)
    """
    recipient_id = serializers.IntegerField(required=True)
    message = serializers.CharField(
        required=True,
        max_length=280,
        allow_blank=False,
    )

    def validate_message(self, value):
        stripped = value.strip()
        if not stripped:
            raise serializers.ValidationError("Message cannot be empty or whitespace only.")
        return value


class KudosFeedSerializer(serializers.Serializer):
    """
    Serializes feed entries for GET /kudos/feed.
    Fields: id, sender_name, recipient_name, message, created_at
    """
    id = serializers.IntegerField()
    sender_name = serializers.SerializerMethodField()
    recipient_name = serializers.SerializerMethodField()
    message = serializers.CharField()
    created_at = serializers.DateTimeField()

    def get_sender_name(self, obj):
        return obj.sender.get_full_name() or obj.sender.username

    def get_recipient_name(self, obj):
        return obj.recipient.get_full_name() or obj.recipient.username


class KudosAdminFeedSerializer(KudosFeedSerializer):
    """
    Extends KudosFeedSerializer with moderation fields for GET /kudos/feed/admin.
    Fields: all feed fields + status, is_visible, moderated_by_name, moderated_at,
            reason_for_moderation
    """
    status = serializers.CharField()
    is_visible = serializers.BooleanField()
    moderated_by_name = serializers.SerializerMethodField()
    moderated_at = serializers.DateTimeField(allow_null=True)
    reason_for_moderation = serializers.CharField(allow_null=True)

    def get_moderated_by_name(self, obj):
        if obj.moderated_by:
            return obj.moderated_by.get_full_name() or obj.moderated_by.username
        return None


class EmployeeSerializer(serializers.Serializer):
    """
    Serializes employee data for GET /employees/active.
    Fields: id, username, first_name, last_name, full_name (computed)
    """
    id = serializers.IntegerField()
    username = serializers.CharField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    full_name = serializers.SerializerMethodField()

    def get_full_name(self, obj):
        return obj.get_full_name() or obj.username


class ModerateKudosSerializer(serializers.Serializer):
    """
    Validates the PATCH /kudos/:id/moderate request body.
    Fields: reason (str, required)
    """
    reason = serializers.CharField(required=True, allow_blank=False)
