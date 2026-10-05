"""Delivery aggregators (INT-07). ``fake`` is in-memory; ``live`` calls the provider."""

from .base import (
    AggregatorAdapter,
    Credentials,
    MenuPushItem,
    ProviderError,
    ProviderEvent,
    ProviderLine,
    ProviderModifier,
    ProviderOrder,
    StatusUpdate,
)
from .fake import FakeAggregator
from .live import LiveAggregator

PROVIDERS = ("ubereats", "doordash")

__all__ = [
    "PROVIDERS",
    "AggregatorAdapter",
    "Credentials",
    "FakeAggregator",
    "LiveAggregator",
    "MenuPushItem",
    "ProviderError",
    "ProviderEvent",
    "ProviderLine",
    "ProviderModifier",
    "ProviderOrder",
    "StatusUpdate",
]
