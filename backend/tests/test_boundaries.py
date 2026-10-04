"""Architecture §4.1: no app imports another app's models (core base models excepted)."""

import ast
from pathlib import Path

APPS_DIR = Path(__file__).resolve().parent.parent / "apps"
SHARED = {"core"}


def _imported_modules(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names.extend(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
    return names


def test_no_cross_app_model_imports() -> None:
    violations: list[str] = []
    for path in APPS_DIR.rglob("*.py"):
        rel = path.relative_to(APPS_DIR)
        app = rel.parts[0]
        if "migrations" in rel.parts or "tests" in rel.parts or "management" in rel.parts:
            continue
        for module in _imported_modules(ast.parse(path.read_text())):
            parts = module.split(".")
            if len(parts) >= 3 and parts[0] == "apps" and parts[2] == "models":
                other = parts[1]
                if other != app and other not in SHARED:
                    violations.append(f"apps/{rel}: {module}")
    assert not violations, "Cross-app model imports:\n" + "\n".join(sorted(set(violations)))
