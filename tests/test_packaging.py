"""Packaging contract: one version source, typed package, no runtime dependencies."""

from __future__ import annotations

import importlib.metadata
import subprocess
import sys
import tomllib
from pathlib import Path

import samya
from samya import _native

REPO = Path(__file__).resolve().parents[1]


def test_cargo_wheel_and_module_versions_agree() -> None:
    cargo = tomllib.loads((REPO / "Cargo.toml").read_text())["workspace"]["package"]["version"]
    assert samya.__version__ == cargo
    assert _native.core_version() == cargo
    assert importlib.metadata.version("samya") == cargo


def test_no_runtime_dependencies_and_python_floor() -> None:
    meta = importlib.metadata.metadata("samya")
    assert meta.get_all("Requires-Dist") in (None, []) or all(
        "extra ==" in r for r in meta.get_all("Requires-Dist") or []
    )
    assert meta["Requires-Python"] == ">=3.11"
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert pyproject["project"]["dependencies"] == []
    assert "abi3-py311" in (REPO / "crates" / "samya-python" / "Cargo.toml").read_text()


def test_development_tools_are_a_group_not_a_published_extra() -> None:
    """Review #22: the development tools live in a dependency group, so the wheel metadata names no extra."""
    meta = importlib.metadata.metadata("samya")
    assert meta.get_all("Provides-Extra") in (None, [])
    assert not any("extra ==" in r for r in meta.get_all("Requires-Dist") or [])
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert "optional-dependencies" not in pyproject["project"]
    assert "maturin>=1.7,<2" in pyproject["dependency-groups"]["dev"]


def test_typed_marker_and_stub_ship() -> None:
    pkg = Path(samya.__file__).parent
    assert (pkg / "py.typed").exists()
    assert (REPO / "python" / "samya" / "_native.pyi").exists()


def test_python_dash_m_entry_point() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "samya", "--help"], capture_output=True, text=True, check=True
    )
    assert "conformance-adapter" in proc.stdout


def test_public_api_is_exported() -> None:
    for name in samya.__all__:
        assert hasattr(samya, name), name
