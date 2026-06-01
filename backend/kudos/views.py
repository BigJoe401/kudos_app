"""
API views for the Kudos Feed feature.

All endpoints require authentication via JWT Bearer token.
Admin-only endpoints require is_staff=True.
"""

from datetime import timedelta
from typing import Optional

from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from kudos.permissions import IsAdminEmployee, get_current_user_or_401
from kudos.repositories import (
    EmployeeRepository,
    KudosRepository,
    ModerationRepository,
)
from kudos.serializers import (
    EmployeeSerializer,
    KudosAdminFeedSerializer,
    KudosFeedSerializer,
    KudosSubmitSerializer,
    ModerateKudosSerializer,
)
from kudos.services.abuse_prevention import check_active_suspension, check_and_record_coordinated_pattern
from kudos.services.prohibited_terms import check_message
from kudos.services.rate_limiter import check_and_record as check_rate_limit


# ---------------------------------------------------------------------------
# POST /kudos — Submit a Kudos
# ---------------------------------------------------------------------------

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def kudos_submit(request: Request) -> Response:
    """
    Submit a new kudos.

    Validation pipeline (executed in order; first failure short-circuits):
      1. JWT valid (middleware) → 401
      2. recipient_id exists and is active → 422
      3. recipient_id ≠ sender_id → 422
      4. message non-empty and ≤ 280 chars → 422
      5. proxy relationship check → 403
      6. active suspension check → 429
      7. rate limit check → 429 + retry_after_seconds
      8. duplicate check → 409
      9. prohibited terms check → 422
      10. coordinated pattern check → 429 + trigger suspension
    """
    serializer = KudosSubmitSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)

    sender = get_current_user_or_401(request)
    recipient_id = serializer.validated_data['recipient_id']
    message = serializer.validated_data['message']

    # Step 2: recipient exists and is active
    recipient = EmployeeRepository.find_by_id(recipient_id)
    if recipient is None:
        return Response(
            {"error": "Recipient not found or inactive"},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    # Step 3: no self-kudos (already enforced by model constraint, but fail fast)
    if recipient_id == sender.id:
        return Response(
            {"error": "Cannot send kudos to yourself"},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    # Step 5: proxy relationship check
    if EmployeeRepository.check_proxy_relationship(sender.id, recipient_id):
        return Response(
            {"error": "Submission not permitted"},
            status=status.HTTP_403_FORBIDDEN,
        )

    # Step 6: active suspension check
    is_suspended, suspended_until = check_active_suspension(sender.id)
    if is_suspended:
        retry_after = int((suspended_until - timezone.now()).total_seconds())
        return Response(
            {
                "error": "Too many requests",
                "retry_after_seconds": max(1, retry_after),
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    # Step 7: rate limit check
    allowed, retry_after = check_rate_limit(sender.id)
    if not allowed:
        return Response(
            {
                "error": "Too many requests",
                "retry_after_seconds": retry_after,
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    # Step 8: duplicate check
    normalized_message = KudosRepository.normalize_message(message)
    if KudosRepository.check_duplicate(sender.id, recipient_id, normalized_message):
        return Response(
            {"error": "Duplicate submission"},
            status=status.HTTP_409_CONFLICT,
        )

    # Step 9: prohibited terms check
    if check_message(message):
        return Response(
            {"error": "Message contains inappropriate language"},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    # Step 10: coordinated pattern check
    is_coordinated, retry_after = check_and_record_coordinated_pattern(
        sender.id, recipient_id
    )
    if is_coordinated:
        return Response(
            {
                "error": "Too many requests",
                "retry_after_seconds": retry_after,
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    # All checks passed — create the kudos
    kudos = KudosRepository.insert(sender.id, recipient_id, message)

    return Response(
        {
            "id": kudos.id,
            "sender_id": kudos.sender_id,
            "recipient_id": kudos.recipient_id,
            "message": kudos.message,
            "created_at": kudos.created_at.isoformat(),
        },
        status=status.HTTP_201_CREATED,
    )


# ---------------------------------------------------------------------------
# GET /kudos/feed — Public Feed
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def kudos_feed(request: Request) -> Response:
    """
    Public feed: deleted_at IS NULL AND is_visible=True.
    Returns paginated entries in reverse-chronological order.
    """
    limit = min(int(request.query_params.get('limit', 50)), 100)
    before_id = request.query_params.get('before_id')
    if before_id is not None:
        try:
            before_id = int(before_id)
        except ValueError:
            before_id = None

    entries = KudosRepository.find_feed(limit=limit, before_id=before_id)
    serializer = KudosFeedSerializer(entries, many=True)

    next_cursor = None
    if len(entries) == limit:
        # Use the last entry's ID as cursor for next page
        next_cursor = entries.last().id

    return Response(
        {
            "data": serializer.data,
            "next_cursor": next_cursor,
        }
    )


# ---------------------------------------------------------------------------
# GET /kudos/feed/admin — Admin Feed
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAdminEmployee])
def kudos_admin_feed(request: Request) -> Response:
    """
    Admin feed: all non-deleted kudos with computed status.
    Supports optional status_filter query param.
    """
    limit = min(int(request.query_params.get('limit', 50)), 100)
    before_id = request.query_params.get('before_id')
    if before_id is not None:
        try:
            before_id = int(before_id)
        except ValueError:
            before_id = None

    status_filter = request.query_params.get('status')
    if status_filter not in ('published', 'hidden', 'pending_review', None):
        return Response(
            {"error": "Invalid status filter"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    entries = KudosRepository.find_admin_feed(
        limit=limit,
        before_id=before_id,
        status_filter=status_filter,
    )
    serializer = KudosAdminFeedSerializer(entries, many=True)

    next_cursor = None
    if len(entries) == limit:
        next_cursor = entries.last().id

    return Response(
        {
            "data": serializer.data,
            "next_cursor": next_cursor,
        }
    )


# ---------------------------------------------------------------------------
# GET /employees/active — Active Employee List
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def active_employees(request: Request) -> Response:
    """
    Return all active employees, excluding the authenticated user.
    Used to populate the recipient selector in the Kudos Form.
    """
    sender = get_current_user_or_401(request)
    employees = EmployeeRepository.find_active_employees(exclude_user_id=sender.id)
    serializer = EmployeeSerializer(employees, many=True)
    return Response(serializer.data)


# ---------------------------------------------------------------------------
# POST /kudos/:id/report — Report a Kudos
# ---------------------------------------------------------------------------

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def kudos_report(request: Request, kudos_id: int) -> Response:
    """
    Report a kudos entry. Triggers admin notification when report count reaches 5.
    """
    kudos = KudosRepository.find_by_id(kudos_id)
    if kudos is None or kudos.deleted_at is not None:
        raise NotFound({"error": "Kudos not found"})

    sender = get_current_user_or_401(request)

    try:
        report_count = ModerationRepository.insert_report(kudos_id, sender.id)
    except Exception:
        return Response(
            {"error": "You have already reported this kudos"},
            status=status.HTTP_409_CONFLICT,
        )

    # If 5 reports reached, notify admins
    if report_count >= 5:
        ModerationRepository.notify_admins(kudos_id, report_count)

    return Response(
        {"message": "Report received."},
        status=status.HTTP_201_CREATED,
    )


# ---------------------------------------------------------------------------
# PATCH /kudos/:id/moderate — Hide a Kudos
# ---------------------------------------------------------------------------

@api_view(['PATCH'])
@permission_classes([IsAdminEmployee])
def kudos_moderate(request: Request, kudos_id: int) -> Response:
    """
    Hide a kudos. Sets is_visible=False, moderated_by, moderated_at, reason_for_moderation.
    """
    kudos = KudosRepository.find_by_id(kudos_id)
    if kudos is None or kudos.deleted_at is not None:
        raise NotFound({"error": "Kudos not found"})

    # Check if already moderated
    if not kudos.is_visible or kudos.deleted_at is not None:
        return Response(
            {"error": "Kudos has already been moderated"},
            status=status.HTTP_409_CONFLICT,
        )

    serializer = ModerateKudosSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    reason = serializer.validated_data['reason']

    admin = get_current_user_or_401(request)
    updated = ModerationRepository.hide_kudos(kudos_id, admin.id, reason)

    if not updated:
        return Response(
            {"error": "Kudos not found or already moderated"},
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {"message": "Kudos hidden successfully."},
        status=status.HTTP_200_OK,
    )


# ---------------------------------------------------------------------------
# DELETE /kudos/:id — Delete a Kudos
# ---------------------------------------------------------------------------

@api_view(['DELETE'])
@permission_classes([IsAdminEmployee])
def kudos_delete(request: Request, kudos_id: int) -> Response:
    """
    Soft-delete a kudos. Sets deleted_at=NOW().
    """
    kudos = KudosRepository.find_by_id(kudos_id)
    if kudos is None:
        raise NotFound({"error": "Kudos not found"})

    updated = KudosRepository.soft_delete(kudos_id)
    if not updated:
        return Response(
            {"error": "Kudos not found"},
            status=status.HTTP_404_NOT_FOUND,
        )

    return Response(
        {"message": "Kudos deleted successfully."},
        status=status.HTTP_200_OK,
    )
