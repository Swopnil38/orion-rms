"""Roles and the permission matrix (PRD §3, Architecture §6).

Permissions are strings of the form ``<domain>.<action>``. A user's effective permissions at a
location are the union of the permissions of every role they hold there (or org-wide).
Later releases add permissions here as their features land.
"""

from django.db import models


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    GM = "gm", "General manager"
    SHIFT_MANAGER = "shift_manager", "Shift manager"
    CHEF = "chef", "Chef"
    SERVER = "server", "Server"
    CASHIER = "cashier", "Cashier"
    HOST = "host", "Host"
    COOK = "cook", "Cook"
    STAFF = "staff", "Staff"


# Location
LOCATION_VIEW = "location.view"
LOCATION_MANAGE = "location.manage"
# Devices (PLT-04)
DEVICES_MANAGE = "devices.manage"
# Staff self-service
SELF_PROFILE = "self.profile"
# Menu (MNU-01..05, POS-06 tax setup)
MENU_VIEW = "menu.view"
MENU_EDIT = "menu.edit"
MENU_EIGHTY_SIX = "menu.eighty_six"
# Inventory (MNU-04, INV-01..06, KDS-06)
INVENTORY_VIEW = "inventory.view"
INVENTORY_EDIT = "inventory.edit"
INVENTORY_RECEIVE = "inventory.receive"
INVENTORY_COUNT = "inventory.count"
INVENTORY_APPROVE_COUNT = "inventory.approve_count"
INVENTORY_PURCHASE = "inventory.purchase"
INVENTORY_PREP = "inventory.prep"

ALL_ROLES = frozenset(Role.values)

PERMISSION_ROLES: dict[str, frozenset[str]] = {
    LOCATION_VIEW: ALL_ROLES,
    LOCATION_MANAGE: frozenset({Role.OWNER, Role.GM}),
    DEVICES_MANAGE: frozenset({Role.OWNER, Role.GM}),
    SELF_PROFILE: ALL_ROLES,
    MENU_VIEW: ALL_ROLES,
    MENU_EDIT: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    MENU_EIGHTY_SIX: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF, Role.COOK, Role.SERVER, Role.CASHIER}
    ),
    INVENTORY_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF, Role.COOK}),
    INVENTORY_EDIT: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    INVENTORY_RECEIVE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    INVENTORY_COUNT: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF, Role.COOK}),
    INVENTORY_APPROVE_COUNT: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    INVENTORY_PURCHASE: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    INVENTORY_PREP: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF, Role.COOK}),
}

ALL_PERMISSIONS = frozenset(PERMISSION_ROLES)


def permissions_for_roles(roles: frozenset[str] | set[str]) -> frozenset[str]:
    return frozenset(perm for perm, allowed in PERMISSION_ROLES.items() if allowed & set(roles))
