"""Demo order settings, discounts and reason codes."""

from typing import Any

from apps.orders import selectors, services

REASONS = {
    "void": ["Guest changed mind", "Entered in error", "Kitchen error", "86'd after send"],
    "comp": ["Birthday", "Service recovery", "Manager guest"],
    "discount": ["Regular", "Staff meal", "Promotion"],
    "refund": ["Overcharged", "Quality complaint"],
    "pay_out": ["Supplier cash", "Petty cash"],
}

DISCOUNTS = [
    {"name": "Happy hour 20%", "kind": "percent", "value": 2000, "requires_approval": False},
    {"name": "Staff meal 50%", "kind": "percent", "value": 5000, "requires_approval": True},
    {"name": "$5 off", "kind": "amount", "value": 500, "requires_approval": False},
]


def seed_orders(org: Any, location: Any) -> None:
    services.update_settings(
        location=location,
        data={
            "auto_gratuity_party_size": 8,
            "auto_gratuity_bp": 1800,
            "discount_limit_without_approval_bp": 1000,
            "tip_presets_bp": [1800, 2000, 2200],
        },
    )
    existing = {(r.kind, r.label) for r in selectors.reason_codes(org)}
    for kind, labels in REASONS.items():
        for label in labels:
            if (kind, label) not in existing:
                services.save_reason_code(organization=org, data={"kind": kind, "label": label})
    names = {d.name for d in selectors.discounts(org)}
    for d in DISCOUNTS:
        if d["name"] not in names:
            services.save_discount(organization=org, data=d)
