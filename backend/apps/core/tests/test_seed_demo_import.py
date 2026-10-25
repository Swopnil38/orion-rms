"""`seed_demo` must load without dev-only packages: the production image has no freezegun."""

import importlib
import sys

import pytest

COMMAND = "apps.core.management.commands.seed_demo"
HISTORY = "apps.core.management.seed.history"


def test_seed_demo_command_imports_without_freezegun(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "freezegun", None)  # makes `import freezegun` fail
    monkeypatch.delitem(sys.modules, COMMAND, raising=False)
    monkeypatch.delitem(sys.modules, HISTORY, raising=False)
    module = importlib.import_module(COMMAND)
    assert hasattr(module, "Command")
