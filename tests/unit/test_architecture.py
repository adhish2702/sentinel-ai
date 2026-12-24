"""Keeps the package dependency direction from docs/ARCHITECTURE.md true."""

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGES = {"shared", "ml_engine", "recommendation_engine", "deep_learning", "computer_vision", "nlp_engine", "mlops", "backend"}
ALLOWED = {
    "shared": set(),
    "ml_engine": {"shared", "deep_learning"},  # optional deep model next to the classic ones
    "recommendation_engine": {"shared", "ml_engine", "deep_learning"},  # touch-map roles, when that model exists
    "deep_learning": {"shared", "ml_engine"},
    "computer_vision": {"shared"},
    "nlp_engine": {"shared", "ml_engine", "recommendation_engine"},
    "mlops": {"shared", "ml_engine", "recommendation_engine", "deep_learning", "computer_vision", "nlp_engine"},
}


def imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return found & PACKAGES


@pytest.mark.parametrize("package", sorted(ALLOWED))
def test_dependency_direction(package):
    broken = {
        f"{path.relative_to(ROOT)} imports {name}"
        for path in (ROOT / package).rglob("*.py")
        for name in imports(path) - ALLOWED[package] - {package}
    }
    assert not broken, "\n".join(sorted(broken))
