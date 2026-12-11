"""The two installers: «Звірка» upgrades the old hub program in place, «Рукопис» is separate."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PASSPORT_ISS = ROOT / "packages" / "passport" / "packaging" / "installer.iss"
HANDWRITING_ISS = ROOT / "packages" / "handwriting" / "packaging" / "installer.iss"


def _app_id(iss: str) -> str:
    m = re.search(r"^AppId=(.+)$", iss, re.M)
    assert m, "AppId missing"
    return m.group(1).strip()


def test_passport_installer_upgrades_in_place():
    iss = PASSPORT_ISS.read_text(encoding="utf-8")
    assert _app_id(iss) == "{{6B0E3B8C-5D2F-4E7A-9C51-2F8A7D3E4B10}"  # the 0.3.x hub's AppId
    assert r"DefaultDirName={localappdata}\Programs\Zvirka" in iss
    # The old AI model and stale hub files go before the new files are copied.
    assert "[InstallDelete]" in iss and r'Name: "{app}\_internal"' in iss
    assert "gguf" not in iss  # no AI model in «Звірка»


def test_installers_are_distinct_programs():
    p = PASSPORT_ISS.read_text(encoding="utf-8")
    r = HANDWRITING_ISS.read_text(encoding="utf-8")
    assert _app_id(p) != _app_id(r)
    assert r"DefaultDirName={localappdata}\Programs\Rukopys" in r
    assert '#define AppName "Рукопис"' in r and "rukopys-setup-" in r
    assert '#define AppExe "Rukopys.exe"' in r
    assert "[InstallDelete]" in r and r'Name: "{app}\_internal"' in r
