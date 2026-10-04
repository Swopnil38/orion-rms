"""CLAUDE.md §9: demo seed data still loads, and loading it twice leaves one copy."""

import pytest
from django.core.management import call_command

from apps.tenancy.models import Location


@pytest.mark.django_db
def test_seed_demo_loads_twice(settings) -> None:
    settings.DEBUG = True
    call_command("seed_demo", verbosity=0)
    call_command("seed_demo", verbosity=0)
    assert Location.objects.filter(slug="downtown").count() == 1
