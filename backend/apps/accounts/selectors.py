from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db.models import Q, QuerySet

from apps.core import errors
from apps.tenancy import selectors as tenancy_selectors

from .models import Membership, MfaDevice, MfaRecoveryCode, User
from .permissions import permissions_for_roles


@dataclass(frozen=True)
class LocationAccess:
    location: Any
    roles: frozenset[str]
    permissions: frozenset[str]


def memberships_for_user(user: User) -> QuerySet[Membership]:
    return Membership.objects.filter(user=user, user__is_active=True)


def roles_at_location(user: User, location: Any) -> frozenset[str]:
    """Roles the user holds at ``location``, including org-wide roles in its organization."""
    roles = (
        memberships_for_user(user)
        .filter(organization_id=location.organization_id)
        .filter(Q(location__isnull=True) | Q(location_id=location.id))
        .values_list("role", flat=True)
    )
    return frozenset(roles)


def is_member_at_location(user: User, location: Any) -> bool:
    return bool(roles_at_location(user, location))


def holds_any_role(user: User, roles: Any) -> bool:
    """True when the user holds one of ``roles`` anywhere (any organization or location)."""
    return memberships_for_user(user).filter(role__in=list(roles)).exists()


def organization_ids_for_user(user: User) -> list[Any]:
    return list(memberships_for_user(user).values_list("organization_id", flat=True).distinct())


def mfa_device(user: User) -> MfaDevice | None:
    return MfaDevice.objects.filter(user=user).first()


def mfa_enrolled(user: User) -> bool:
    return MfaDevice.objects.filter(user=user, confirmed_at__isnull=False).exists()


def recovery_codes_remaining(user: User) -> int:
    return MfaRecoveryCode.objects.filter(user=user, used_at__isnull=True).count()


def get_member_by_public_id(location: Any, public_id: Any) -> User:
    """A user with a role at ``location``, looked up by their public UUID (404 otherwise)."""
    user = User.objects.filter(public_id=public_id).first()
    if user is None or not is_member_at_location(user, location):
        raise errors.NotFound("That person does not work here.")
    return user


def accessible_locations(user: User) -> list[LocationAccess]:
    memberships = list(memberships_for_user(user).values("organization_id", "location_id", "role"))
    org_wide = {m["organization_id"] for m in memberships if m["location_id"] is None}
    direct = {m["location_id"] for m in memberships if m["location_id"] is not None}
    result: list[LocationAccess] = []
    for location in tenancy_selectors.locations_for_scopes(org_ids=org_wide, location_ids=direct):
        roles = frozenset(
            m["role"]
            for m in memberships
            if m["organization_id"] == location.organization_id
            and m["location_id"] in (None, location.id)
        )
        result.append(
            LocationAccess(location=location, roles=roles, permissions=permissions_for_roles(roles))
        )
    return result


def users_with_permission(location: Any, permission: str) -> list[int]:
    """IDs of active users holding ``permission`` at ``location`` (for notifications)."""
    from .permissions import PERMISSION_ROLES

    roles = PERMISSION_ROLES.get(permission, frozenset())
    return list(
        Membership.objects.filter(
            organization_id=location.organization_id, role__in=roles, user__is_active=True
        )
        .filter(Q(location__isnull=True) | Q(location_id=location.id))
        .values_list("user_id", flat=True)
        .distinct()
    )


def get_staff_member(location: Any, user_id: int) -> User:
    """A user with a role at ``location`` (e.g. the new server on a transferred check)."""
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None or not is_member_at_location(user, location):
        raise errors.NotFound("That person does not work here.")
    return user


@dataclass(frozen=True)
class StaffMember:
    user: User
    roles: frozenset[str]


def staff_at_location(location: Any) -> list[StaffMember]:
    """Everyone with a role at ``location`` (location-specific or org-wide memberships)."""
    rows: dict[int, set[str]] = {}
    users: dict[int, User] = {}
    for m in (
        Membership.objects.filter(organization_id=location.organization_id, user__is_active=True)
        .filter(Q(location=location) | Q(location__isnull=True))
        .select_related("user")
    ):
        rows.setdefault(m.user_id, set()).add(m.role)
        users[m.user_id] = m.user
    return sorted(
        (StaffMember(user=users[uid], roles=frozenset(r)) for uid, r in rows.items()),
        key=lambda s: s.user.full_name,
    )
