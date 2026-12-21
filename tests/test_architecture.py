"""Enforces which layer may import which (see the MVC restructure design doc)."""
import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "src" / "n64bot"
EXEMPT = {"n64bot", "n64bot.main"}
ALLOWED = {
    "config": set(),
    "models": {"config", "models"},
    "services": {"config", "models", "services"},
    "controllers": {"config", "models", "services", "views"},
    "views": {"config", "models"},
}


def internal_imports(source: str, module: str, is_package: bool) -> set[str]:
    """Absolute names of everything imported from n64bot, anywhere in the source."""
    package = module.split(".") if is_package else module.split(".")[:-1]
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module.split(".") if node.module else []
            if node.level:
                base = package[: len(package) - node.level + 1] + base
            if base == ["n64bot"]:  # from n64bot import services
                found.update(f"n64bot.{a.name}" for a in node.names)
            else:
                found.add(".".join(base))
    return {name for name in found if name.split(".")[0] == "n64bot"}


def violations(source: str, module: str, is_package: bool = False) -> list[str]:
    layer = module.split(".")[1]
    if layer not in ALLOWED:
        return [f"{module} is not in a known layer"]
    return [
        f"{module} imports {name}"
        for name in sorted(internal_imports(source, module, is_package))
        if name == "n64bot" or name.split(".")[1] not in ALLOWED[layer]
    ]


def test_layers_respect_dependency_rule():
    found, checked = [], 0
    for path in sorted(SRC.rglob("*.py")):
        parts = path.relative_to(SRC.parent).with_suffix("").parts
        is_package = parts[-1] == "__init__"
        module = ".".join(parts[:-1] if is_package else parts)
        if module in EXEMPT:
            continue
        checked += 1
        found += violations(path.read_text(encoding="utf-8"), module, is_package)
    assert checked > 10
    assert found == []


@pytest.mark.parametrize(
    "source",
    [
        "from n64bot.services.llm import LLM",
        "import n64bot.services.llm",
        "from n64bot import services",
        "from ..services import llm",
        "from .. import services",
        "def f():\n    from n64bot.services.llm import LLM",
        "if TYPE_CHECKING:\n    from n64bot.services.llm import LLM",
        "from n64bot.main import serve",
    ],
)
def test_checker_catches_violations(source):
    assert violations(source, "n64bot.models.store")


def test_checker_resolves_relative_imports_in_packages():
    assert violations("from .services import llm", "n64bot.models", is_package=True) == []
    assert violations("from ..services import llm", "n64bot.models", is_package=True)


def test_checker_allows_legal_imports():
    source = "import json\nfrom n64bot.config import Settings\nfrom .pages import PageText"
    assert violations(source, "n64bot.models.store") == []
