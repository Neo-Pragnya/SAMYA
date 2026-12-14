"""The documentation site and README say only what the repository supports.

- The landing-page counts in website/src/lib/site.ts (STATS) are recounted from the repository, with the method
  the comment above STATS states. The test count is a floor (tests are only ever added), so it stays true until
  someone raises it.
- The site takes its version from Cargo.toml, not from a number typed in site.ts.
- Every image in README.md is an absolute raw.githubusercontent.com URL on main whose file exists here, so it
  resolves on GitHub and on PyPI once this tree is on main.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SITE_TS = REPO / "website" / "src" / "lib" / "site.ts"
RAW = "https://raw.githubusercontent.com/Neo-Pragnya/SAMYA/main/"


def _stats() -> dict[str, int]:
    text = SITE_TS.read_text(encoding="utf-8")
    block = text[text.index("export const STATS") :]
    block = block[: block.index("];")]
    found = re.findall(r'label: "([^"]+)", value: "(\d+)"', block)
    return {label: int(value) for label, value in found}


def _stat(prefix: str) -> int:
    matches = [v for k, v in _stats().items() if k.startswith(prefix)]
    assert len(matches) == 1, f"one STATS entry starting {prefix!r} expected, found {matches}"
    return matches[0]


def test_docs_site_acceptance_criteria_count() -> None:
    rows = re.findall(
        r"^\| [A-Z-]+ \| `[A-Z-]+-AC[0-9]+` \| pass \|",
        (REPO / "docs" / "traceability.md").read_text(encoding="utf-8"),
        flags=re.M,
    )
    assert _stat("Acceptance criteria") == len(rows)


def test_docs_site_vector_count() -> None:
    vectors = json.loads((REPO / "conformance" / "vectors.json").read_text(encoding="utf-8"))
    assert _stat("Golden conformance vectors") == len(vectors["vectors"])


def test_docs_site_public_function_count() -> None:
    init = ast.parse((REPO / "python" / "samya" / "__init__.py").read_text(encoding="utf-8"))
    exported: list[str] = []
    for node in init.body:  # __all__ = [...] and the later __all__ += [...] blocks
        value = None
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets)
        ) or (
            isinstance(node, ast.AugAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "__all__"
        ):
            value = node.value
        if isinstance(value, ast.List | ast.Tuple):
            exported += [
                e.value
                for e in value.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, str)
            ]
    defs: set[str] = set()
    for path in (REPO / "python" / "samya").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        defs |= {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    functions = [n for n in exported if n.islower() and n in defs and not n.startswith("__")]
    assert _stat("Public API functions") == len(functions)


def test_docs_site_schema_count() -> None:
    names: set[str] = set()
    for path in (REPO / "crates" / "samya-core" / "src").rglob("*.rs"):
        for m in re.finditer(r'"(samya\.[a-z-]+)(?:/1)?"', path.read_text(encoding="utf-8")):
            names.add(m.group(1))
    assert _stat("Versioned record schemas") == len(names)


def test_docs_site_cli_command_count() -> None:
    run = subprocess.run(
        [sys.executable, "-m", "samya", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    choices = re.search(r"\{([a-z,-]+)\}", run.stdout)
    assert choices is not None, run.stdout
    assert _stat("CLI commands") == len(choices.group(1).split(","))


def test_docs_site_test_count_is_a_floor() -> None:
    rust = sum(
        len(re.findall(r"^\s*#\[test\]", p.read_text(encoding="utf-8"), flags=re.M))
        for p in (REPO / "crates").rglob("*.rs")
    )
    python = sum(
        len(re.findall(r"^\s*(?:async )?def test_", p.read_text(encoding="utf-8"), flags=re.M))
        for p in (REPO / "tests").rglob("*.py")
    )
    assert _stat("Rust and Python test functions") <= rust + python


def test_docs_site_version_comes_from_cargo() -> None:
    text = SITE_TS.read_text(encoding="utf-8")
    assert "version: import.meta.env.SAMYA_VERSION" in text
    assert not re.search(r'version:\s*"\d', text), "site.ts must not type the version"
    config = (REPO / "website" / "astro.config.mjs").read_text(encoding="utf-8")
    assert "../Cargo.toml" in config and "SAMYA_VERSION" in config


def test_docs_site_readme_images_resolve_on_main() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    images = re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", readme)
    images += re.findall(r'<img[^>]+src="([^"]+)"', readme)
    assert images
    for url in images:
        if url.startswith("https://img.shields.io/"):
            continue
        assert url.startswith(RAW), f"{url}: README images must be absolute raw URLs on main"
        assert (REPO / url[len(RAW) :]).is_file(), f"{url}: no such file in the repository"
