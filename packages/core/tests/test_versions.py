"""One version everywhere: package metadata, the program's __version__, the installer script and
the first heading of its CHANGES file (which the release tool refuses to publish without)."""

import importlib
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[2]  # packages/


@pytest.mark.parametrize(
    "folder,module",
    [("passport", "passcheck"), ("handwriting", "rukopys")],
)
def test_versions_agree_everywhere(folder, module):
    v = importlib.import_module(module).__version__
    assert f'version = "{v}"' in (PKG / folder / "pyproject.toml").read_text()
    iss = (PKG / folder / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert f'#define AppVersion "{v}"' in iss
    changes = (PKG / folder / "CHANGES_uk.txt").read_text(encoding="utf-8")
    assert changes.startswith(f"## {v}\n")


def test_core_version_matches_the_programs():
    import zvirka_core

    assert zvirka_core.__version__ == importlib.import_module("passcheck").__version__
    assert f'version = "{zvirka_core.__version__}"' in (PKG / "core" / "pyproject.toml").read_text()
