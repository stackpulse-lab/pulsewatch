"""Packaging metadata must never drift from pulsewatch.__version__.

The service reports its version from ``pulsewatch.__version__`` at runtime,
while wheel/sdist metadata comes from ``pyproject.toml``.  A stale static
``version =`` in pyproject silently makes ``pip show pulsewatch`` disagree
with ``pulsewatch.__version__``, so the version is declared as dynamic and
this test keeps the declaration honest on every Python version we support
(stdlib-only: no tomllib, which is 3.11+ only).
"""

import re
import unittest
from pathlib import Path

import pulsewatch

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
INIT = ROOT / "pulsewatch" / "__init__.py"


def _read_project_section(text):
    """Return the text between [project] and the next top-level table."""
    match = re.search(r"^\[project\]\s*$(.*?)(?=^\[)", text, re.MULTILINE | re.DOTALL)
    if not match:
        raise AssertionError("pyproject.toml is missing a [project] section")
    return match.group(1)


class PackagingMetadataTest(unittest.TestCase):
    def test_project_version_is_dynamic(self):
        project = _read_project_section(PYPROJECT.read_text(encoding="utf-8"))
        static_versions = re.findall(r"^version\s*=", project, re.MULTILINE)
        self.assertEqual(
            static_versions,
            [],
            "pyproject.toml must not hardcode a static version; "
            "declare dynamic = [\"version\"] instead",
        )
        self.assertRegex(
            project,
            r"(?m)^dynamic\s*=\s*\[[^\]]*\"version\"[^\]]*\]",
            "pyproject.toml must declare version as dynamic",
        )

    def test_dynamic_version_points_at_package_attr(self):
        text = PYPROJECT.read_text(encoding="utf-8")
        self.assertRegex(
            text,
            r"(?m)^\[tool\.setuptools\.dynamic\]",
            "missing [tool.setuptools.dynamic] table",
        )
        self.assertRegex(
            text,
            r"version\s*=\s*\{\s*attr\s*=\s*\"pulsewatch\.__version__\"\s*\}",
            "dynamic version must read pulsewatch.__version__",
        )

    def test_package_version_is_pep440_like(self):
        self.assertRegex(pulsewatch.__version__, r"^\d+\.\d+\.\d+$")

    def test_init_version_matches_imported_version(self):
        init_text = INIT.read_text(encoding="utf-8")
        declared = re.search(
            r"^__version__\s*=\s*[\"']([^\"']+)[\"']", init_text, re.MULTILINE
        )
        self.assertIsNotNone(declared, "__version__ not found in pulsewatch/__init__.py")
        self.assertEqual(declared.group(1), pulsewatch.__version__)


if __name__ == "__main__":
    unittest.main()
