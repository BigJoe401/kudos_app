"""
Unit tests for kudos/permissions.py

All tests use mock objects so no database connection is required.
The permission classes only inspect user attributes (is_authenticated,
is_active, is_staff) — they never touch the ORM.

Covers:
  - IsActiveEmployee: authenticated active user → True
  - IsActiveEmployee: anonymous user → NotAuthenticated (401)
  - IsActiveEmployee: authenticated but inactive user → False (403)
  - IsAdminEmployee: is_staff=True user → True
  - IsAdminEmployee: is_staff=False user → False (403)
  - IsAdminEmployee: anonymous user → NotAuthenticated (401)
  - get_current_user_or_401: returns user when authenticated
  - get_current_user_or_401: raises NotAuthenticated when anonymous
"""

import pytest
from unittest.mock import MagicMock
from rest_framework.exceptions import NotAuthenticated

from kudos.permissions import IsActiveEmployee, IsAdminEmployee, get_current_user_or_401


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_user(is_authenticated=True, is_active=True, is_staff=False):
    """Return a mock user with the given attribute values."""
    user = MagicMock()
    user.is_authenticated = is_authenticated
    user.is_active = is_active
    user.is_staff = is_staff
    return user


def _make_request(user):
    """Return a minimal mock request carrying the given user."""
    request = MagicMock()
    request.user = user
    return request


def _anonymous_request():
    """Return a mock request with an unauthenticated (anonymous) user."""
    return _make_request(_make_user(is_authenticated=False))


# ---------------------------------------------------------------------------
# IsActiveEmployee
# ---------------------------------------------------------------------------

class TestIsActiveEmployee:
    def test_active_authenticated_user_is_permitted(self):
        """Active, authenticated user should receive True."""
        user = _make_user(is_authenticated=True, is_active=True)
        request = _make_request(user)
        permission = IsActiveEmployee()
        assert permission.has_permission(request, view=None) is True

    def test_anonymous_user_raises_not_authenticated(self):
        """Anonymous request must raise NotAuthenticated (→ 401)."""
        request = _anonymous_request()
        permission = IsActiveEmployee()
        with pytest.raises(NotAuthenticated):
            permission.has_permission(request, view=None)

    def test_inactive_authenticated_user_is_denied(self):
        """Authenticated but inactive user should return False (→ 403)."""
        user = _make_user(is_authenticated=True, is_active=False)
        request = _make_request(user)
        permission = IsActiveEmployee()
        assert permission.has_permission(request, view=None) is False


# ---------------------------------------------------------------------------
# IsAdminEmployee
# ---------------------------------------------------------------------------

class TestIsAdminEmployee:
    def test_staff_user_is_permitted(self):
        """is_staff=True user should receive True."""
        user = _make_user(is_authenticated=True, is_staff=True)
        request = _make_request(user)
        permission = IsAdminEmployee()
        assert permission.has_permission(request, view=None) is True

    def test_non_staff_user_is_denied(self):
        """Authenticated non-staff user should return False (→ 403)."""
        user = _make_user(is_authenticated=True, is_staff=False)
        request = _make_request(user)
        permission = IsAdminEmployee()
        assert permission.has_permission(request, view=None) is False

    def test_anonymous_user_raises_not_authenticated(self):
        """Anonymous request must raise NotAuthenticated (→ 401)."""
        request = _anonymous_request()
        permission = IsAdminEmployee()
        with pytest.raises(NotAuthenticated):
            permission.has_permission(request, view=None)


# ---------------------------------------------------------------------------
# get_current_user_or_401
# ---------------------------------------------------------------------------

class TestGetCurrentUserOr401:
    def test_returns_user_when_authenticated(self):
        """Should return the user object for an authenticated request."""
        user = _make_user(is_authenticated=True)
        request = _make_request(user)
        result = get_current_user_or_401(request)
        assert result is user

    def test_raises_not_authenticated_for_anonymous(self):
        """Should raise NotAuthenticated for an unauthenticated request."""
        request = _anonymous_request()
        with pytest.raises(NotAuthenticated) as exc_info:
            get_current_user_or_401(request)
        # Verify the error detail contains the expected message
        assert "Authentication required" in str(exc_info.value.detail)
