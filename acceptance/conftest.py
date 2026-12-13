"""SAMYA acceptance suite: the shared harness steps (vendored from Ananke Plexus) plus SAMYA-specific ones."""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

# Works under any pytest import mode.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from harness import *  # noqa: F403  (steps, sandbox fixture and the release-gate hooks)
from harness import REPO, Sandbox
from pytest_bdd import then

collect_ignore = ["fixtures"]  # fixture projects are data


def _package_version() -> str:
    cargo = tomllib.loads((REPO / "Cargo.toml").read_text(encoding="utf-8"))
    return str(cargo["workspace"]["package"]["version"])


@then("the output names the package version")
def output_names_version(sandbox: Sandbox) -> None:
    assert sandbox.last.stdout.strip() == f"samya {_package_version()}", sandbox.last.describe()
