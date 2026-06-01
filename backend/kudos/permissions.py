from rest_framework.permissions import BasePermission
from rest_framework.exceptions import NotAuthenticated


def get_current_user_or_401(request):
    """
    Return the authenticated user from the request, or raise NotAuthenticated
    with a structured error body if the request is unauthenticated.
    """
    if not request.user or not request.user.is_authenticated:
        raise NotAuthenticated({"error": "Authentication required"})
    return request.user


class IsActiveEmployee(BasePermission):
    """
    Requires an authenticated, active user.

    - Raises 401 NotAuthenticated for anonymous / unauthenticated requests.
    - Returns False (→ 403 Forbidden) for authenticated but inactive users.
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            raise NotAuthenticated({"error": "Authentication required"})
        return request.user.is_active


class IsAdminEmployee(BasePermission):
    """
    Requires an authenticated user with ``is_staff=True``.

    Used on:
      - PATCH /kudos/:id/moderate
      - DELETE /kudos/:id
      - GET /kudos/feed/admin

    - Raises 401 NotAuthenticated for anonymous / unauthenticated requests.
    - Returns False (→ 403 Forbidden) for authenticated non-staff users.
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            raise NotAuthenticated({"error": "Authentication required"})
        return request.user.is_staff
