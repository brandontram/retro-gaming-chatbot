import importlib
import tomllib
from pathlib import Path

from n64bot.main import lan_ip

PYPROJECT = Path(__file__).parent.parent / "pyproject.toml"


def test_lan_ip_returns_string():
    assert isinstance(lan_ip(), str) and lan_ip()


def test_entry_points_resolve():
    scripts = tomllib.loads(PYPROJECT.read_text())["project"]["scripts"]
    assert set(scripts) == {"n64-ingest", "n64-serve"}
    for target in scripts.values():
        module, attr = target.split(":")
        assert callable(getattr(importlib.import_module(module), attr))
