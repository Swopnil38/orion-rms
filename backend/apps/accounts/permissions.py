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
# Reset another user's MFA (PLT-02 R2)
ACCOUNTS_RESET_MFA = "accounts.reset_mfa"
# Staff self-service
SELF_PROFILE = "self.profile"
# Menu (MNU-01..05, POS-06 tax setup)
MENU_VIEW = "menu.view"
MENU_EDIT = "menu.edit"
MENU_EIGHTY_SIX = "menu.eighty_six"
MENU_PRICE_APPROVE = "menu.price_approve"  # MNU-06: approve SAGE price-change suggestions
# Inventory (MNU-04, INV-01..06, KDS-06)
INVENTORY_VIEW = "inventory.view"
INVENTORY_EDIT = "inventory.edit"
INVENTORY_RECEIVE = "inventory.receive"
INVENTORY_COUNT = "inventory.count"
INVENTORY_APPROVE_COUNT = "inventory.approve_count"
INVENTORY_PURCHASE = "inventory.purchase"
INVENTORY_PREP = "inventory.prep"
INVENTORY_TRANSFER = "inventory.transfer"  # INV-07, checked at each side of a transfer
# Guests (GST-01, GST-06)
GUESTS_VIEW = "guests.view"
GUESTS_EDIT = "guests.edit"
GUESTS_PRIVACY = "guests.privacy"
# Guest engagement (GST-03..05)
LOYALTY_VIEW = "loyalty.view"  # a guest's points, tier and rewards
LOYALTY_REDEEM = "loyalty.redeem"  # apply a reward to a check
LOYALTY_REDEEM_APPROVE = "loyalty.redeem_approve"  # redeem rewards flagged as needing approval
LOYALTY_MANAGE = "loyalty.manage"  # tiers, rewards, program settings, manual adjustments
CAMPAIGNS_VIEW = "campaigns.view"  # segments, campaigns and send logs
CAMPAIGNS_MANAGE = "campaigns.manage"  # draft segments and campaigns
CAMPAIGNS_SEND = "campaigns.send"  # send or schedule a campaign
FEEDBACK_VIEW = "feedback.view"  # survey answers and sentiment
# Floor (FOH-01..04)
FLOOR_VIEW = "floor.view"
FLOOR_EDIT_PLAN = "floor.edit_plan"
FLOOR_MANAGE_RESERVATIONS = "floor.manage_reservations"
FLOOR_SEAT = "floor.seat"

ORDERS_VIEW = "orders.view"
ORDERS_CREATE = "orders.create"
ORDERS_VOID_SENT_ITEM = "orders.void_sent_item"
ORDERS_DISCOUNT = "orders.discount"
ORDERS_COMP = "orders.comp"
ORDERS_REOPEN = "orders.reopen"
ORDERS_MANAGE_SETTINGS = "orders.manage_settings"

PAYMENTS_TAKE = "payments.take"
PAYMENTS_REFUND = "payments.refund"
PAYMENTS_CASH_DRAWER = "payments.cash_drawer"
PAYMENTS_CASH_VARIANCE = "payments.cash_variance"
PAYMENTS_HOUSE_CHARGE = "payments.house_charge"  # charge a check to a house account (POS-04)
PAYMENTS_HOUSE_ACCOUNTS = "payments.house_accounts"  # manage accounts, settle, statements

# Customer-facing display (POS-11): showing a check on it, and being the screen that shows it
DISPLAY_PRESENT = "display.present"
DISPLAY_VIEW = "display.view"

KITCHEN_VIEW = "kitchen.view"
KITCHEN_BUMP = "kitchen.bump"
KITCHEN_MANAGE = "kitchen.manage_stations"

AUDIT_VIEW = "audit.view"
ALERTS_VIEW = "alerts.view"  # the feed itself; each alert also needs its own view permission
REPORTS_VIEW = "reports.view"
REPORTS_SELF = "reports.self"  # own shift report: sales, tips, cash owed
# ATLAS demand forecast (covers and item counts, no money detail): managers and the chef (prep)
FORECAST_VIEW = "forecast.view"
REPORTS_FOOD_COST = "reports.food_cost"  # FIN-04 theoretical vs actual food cost

# Finance (FIN-05)
FINANCE_VIEW = "finance.view"  # P&L by location and org roll-up
FINANCE_EXPENSES = "finance.expenses"  # enter and edit operating expenses

# Public API keys and outbound webhooks (INT-10): owner only
API_MANAGE = "api.manage"
# Accounting sync (FIN-06 / INT-08)
ACCOUNTING_VIEW = "accounting.view"  # journal preview, sync log, reconciliation, mapping
ACCOUNTING_SYNC = "accounting.sync"  # push a day or retry a failed sync
ACCOUNTING_MANAGE = "accounting.manage"  # provider connection, mapping, chart, period locks
ACCOUNTING_POST = "accounting.post"  # in-house ledger: manual entries, reversals, post a day

STAFF_SELF = "staff.self"  # own schedule, availability, time off, swaps, clock
STAFF_VIEW = "staff.view"
STAFF_MANAGE = "staff.manage"
STAFF_WAGES = "staff.wages"
STAFF_DOCUMENTS = "staff.documents"
STAFF_SCHEDULE = "staff.schedule"
STAFF_APPROVE_TIME = "staff.approve_time"

ASSISTANT_USE = "assistant.use"  # AI-ASSIST-01: chat with the ORION Assistant
# Public guest surfaces (FOH-05 online booking, FOH-06 QR ordering): settings, QR codes
PUBLIC_MANAGE = "public.manage"

# Channel partners (INT-07 delivery, INT-09 Reserve with Google)
PARTNERS_VIEW = "partners.view"  # see connections, delivery orders, the failure queue
PARTNERS_OPERATE = "partners.operate"  # accept/reject orders, map items, retry failed jobs
PARTNERS_MANAGE = "partners.manage"  # connect a provider, credentials, auto-accept, menu sync

# Receipt and kitchen printers (INT-04, POS-07)
PRINT_USE = "print.use"  # print a receipt or chit, send a test page, see printers and the queue
PRINT_MANAGE = "print.manage"  # add printers, bridge tokens, retry failed jobs

ALL_ROLES = frozenset(Role.values)

PERMISSION_ROLES: dict[str, frozenset[str]] = {
    LOCATION_VIEW: ALL_ROLES,
    LOCATION_MANAGE: frozenset({Role.OWNER, Role.GM}),
    DEVICES_MANAGE: frozenset({Role.OWNER, Role.GM}),
    ACCOUNTS_RESET_MFA: frozenset({Role.OWNER}),
    SELF_PROFILE: ALL_ROLES,
    MENU_VIEW: ALL_ROLES,
    MENU_EDIT: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    MENU_PRICE_APPROVE: frozenset({Role.OWNER, Role.GM}),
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
    INVENTORY_TRANSFER: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    GUESTS_VIEW: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.HOST, Role.SERVER, Role.CASHIER}
    ),
    GUESTS_EDIT: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.HOST, Role.SERVER, Role.CASHIER}
    ),
    GUESTS_PRIVACY: frozenset({Role.OWNER, Role.GM}),
    LOYALTY_VIEW: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.HOST, Role.SERVER, Role.CASHIER}
    ),
    LOYALTY_REDEEM: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.SERVER, Role.CASHIER}),
    LOYALTY_REDEEM_APPROVE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    LOYALTY_MANAGE: frozenset({Role.OWNER, Role.GM}),
    CAMPAIGNS_VIEW: frozenset({Role.OWNER, Role.GM}),
    CAMPAIGNS_MANAGE: frozenset({Role.OWNER, Role.GM}),
    CAMPAIGNS_SEND: frozenset({Role.OWNER, Role.GM}),
    FEEDBACK_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    FLOOR_VIEW: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.HOST, Role.SERVER, Role.CASHIER, Role.STAFF}
    ),
    FLOOR_EDIT_PLAN: frozenset({Role.OWNER, Role.GM}),
    FLOOR_MANAGE_RESERVATIONS: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.HOST}),
    FLOOR_SEAT: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.HOST, Role.SERVER, Role.STAFF}
    ),
    ORDERS_VIEW: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.SERVER, Role.CASHIER, Role.HOST}
    ),
    ORDERS_CREATE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.SERVER, Role.CASHIER}),
    ORDERS_VOID_SENT_ITEM: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    ORDERS_DISCOUNT: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    ORDERS_COMP: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    ORDERS_REOPEN: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    ORDERS_MANAGE_SETTINGS: frozenset({Role.OWNER, Role.GM}),
    PAYMENTS_TAKE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.SERVER, Role.CASHIER}),
    PAYMENTS_REFUND: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    PAYMENTS_CASH_DRAWER: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CASHIER}),
    PAYMENTS_CASH_VARIANCE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    PAYMENTS_HOUSE_CHARGE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    PAYMENTS_HOUSE_ACCOUNTS: frozenset({Role.OWNER, Role.GM}),
    DISPLAY_PRESENT: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.SERVER, Role.CASHIER}
    ),
    DISPLAY_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    KITCHEN_VIEW: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF, Role.COOK, Role.SERVER}
    ),
    KITCHEN_BUMP: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF, Role.COOK}),
    KITCHEN_MANAGE: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    AUDIT_VIEW: frozenset({Role.OWNER, Role.GM}),
    ALERTS_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    REPORTS_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    REPORTS_SELF: ALL_ROLES,
    FORECAST_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    # Architecture §6: chefs see food cost (not other financials).
    REPORTS_FOOD_COST: frozenset({Role.OWNER, Role.GM, Role.CHEF}),
    FINANCE_VIEW: frozenset({Role.OWNER, Role.GM}),
    FINANCE_EXPENSES: frozenset({Role.OWNER, Role.GM}),
    API_MANAGE: frozenset({Role.OWNER}),
    ACCOUNTING_VIEW: frozenset({Role.OWNER, Role.GM}),
    ACCOUNTING_SYNC: frozenset({Role.OWNER, Role.GM}),
    ACCOUNTING_MANAGE: frozenset({Role.OWNER}),
    ACCOUNTING_POST: frozenset({Role.OWNER, Role.GM}),
    STAFF_SELF: ALL_ROLES,
    STAFF_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    STAFF_MANAGE: frozenset({Role.OWNER, Role.GM}),
    STAFF_WAGES: frozenset({Role.OWNER, Role.GM}),
    STAFF_DOCUMENTS: frozenset({Role.OWNER, Role.GM}),
    STAFF_SCHEDULE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    STAFF_APPROVE_TIME: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    ASSISTANT_USE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.CHEF}),
    PUBLIC_MANAGE: frozenset({Role.OWNER, Role.GM}),
    PARTNERS_VIEW: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    PARTNERS_OPERATE: frozenset({Role.OWNER, Role.GM, Role.SHIFT_MANAGER}),
    PARTNERS_MANAGE: frozenset({Role.OWNER, Role.GM}),
    PRINT_USE: frozenset(
        {Role.OWNER, Role.GM, Role.SHIFT_MANAGER, Role.SERVER, Role.CASHIER, Role.CHEF, Role.COOK}
    ),
    PRINT_MANAGE: frozenset({Role.OWNER, Role.GM}),
}

ALL_PERMISSIONS = frozenset(PERMISSION_ROLES)


def permissions_for_roles(roles: frozenset[str] | set[str]) -> frozenset[str]:
    return frozenset(perm for perm, allowed in PERMISSION_ROLES.items() if allowed & set(roles))


# What a KDS device can do with no one signed in (Architecture §6): kitchen screens, and reprinting
# a chit for a ticket on its screen (POS-07: chits are the fallback when a station is offline).
KDS_DEVICE_PERMISSIONS = frozenset(
    {KITCHEN_VIEW, KITCHEN_BUMP, MENU_VIEW, MENU_EIGHTY_SIX, INVENTORY_PREP, PRINT_USE}
)

# What a customer display can do with no one signed in: show the check it is given, nothing else.
DISPLAY_DEVICE_PERMISSIONS = frozenset({DISPLAY_VIEW})
