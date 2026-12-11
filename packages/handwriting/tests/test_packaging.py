"""«Рукопис» installer and build: a program of its own, never an upgrade of «Звірка».

These run in the «Рукопис» build (it runs only the core and handwriting tests), so a broken
installer or trigger is caught before that build publishes anything.
"""

import re
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HANDWRITING_ISS = ROOT / "packages" / "handwriting" / "packaging" / "installer.iss"
PASSPORT_ISS = ROOT / "packages" / "passport" / "packaging" / "installer.iss"
HANDWRITING_WF = ROOT / ".github" / "workflows" / "build-handwriting.yml"


def _app_id(iss: str) -> str:
    m = re.search(r"^AppId=(.+)$", iss, re.M)
    assert m, "AppId missing"
    return m.group(1).strip()


def test_handwriting_installer_is_a_separate_program():
    r = HANDWRITING_ISS.read_text(encoding="utf-8")
    assert _app_id(r) != _app_id(PASSPORT_ISS.read_text(encoding="utf-8"))
    assert _app_id(r) != "{{6B0E3B8C-5D2F-4E7A-9C51-2F8A7D3E4B10}"  # the old hub's (= «Звірка»)
    assert r"DefaultDirName={localappdata}\Programs\Rukopys" in r
    assert '#define AppName "Рукопис"' in r and "rukopys-setup-" in r
    assert '#define AppExe "Rukopys.exe"' in r
    assert "[InstallDelete]" in r and r'Name: "{app}\_internal"' in r


def test_handwriting_release_tag_does_not_trigger_a_build():
    wf = HANDWRITING_WF.read_text(encoding="utf-8")
    assert 'tags: ["handwriting-v*"]' in wf and "handwriting-installer" in wf
    assert not fnmatch("handwriting-installer-0.4.0", "handwriting-v*")
    assert "bash ../../scripts/publish_release.sh" in wf
