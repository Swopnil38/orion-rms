"""Demo ORION Assistant conversation for the GM (AI-ASSIST-01).

Runs only with the fake LLM so seeding never spends API tokens; the scripted turn performs a
real ``stock_levels`` lookup, so the conversation shows a logged tool call.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings

from apps.accounts.models import User
from apps.assistant import selectors, services
from apps.integrations import llm
from apps.integrations.llm import fake as script


def seed_assistant(location: Any) -> None:
    if settings.INTEGRATIONS_MODE != "fake":
        return
    gm = User.objects.filter(email="gm@demo.orion.local").first()
    if gm is None or selectors.conversations(location, gm).exists():
        return
    fake = llm.fake_llm()
    fake.script(
        script.tool_use("stock_levels", {"below_reorder_only": True}),
        script.text(
            "Here is what is at or below its reorder point, from live on-hand stock as of now. "
            "Want me to draft a purchase order for these? A manager approves it in Alerts."
        ),
    )
    conversation = services.start_conversation(location=location, user=gm)
    services.respond(conversation=conversation, user=gm, text="What's running low?")
