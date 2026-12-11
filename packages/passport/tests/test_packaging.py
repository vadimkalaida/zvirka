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


PASSPORT_WF = ROOT / ".github" / "workflows" / "build-passport.yml"
HANDWRITING_WF = ROOT / ".github" / "workflows" / "build-handwriting.yml"


def test_release_tags_do_not_trigger_builds():
    from fnmatch import fnmatch

    triggers = ["passport-v*", "handwriting-v*"]
    for tag in ("passport-installer-0.4.0", "handwriting-installer-0.4.0"):
        assert not any(fnmatch(tag, t) for t in triggers), tag  # a release must not start a build
    p = PASSPORT_WF.read_text(encoding="utf-8")
    h = HANDWRITING_WF.read_text(encoding="utf-8")
    assert 'tags: ["passport-v*"]' in p and "passport-installer" in p
    assert 'tags: ["handwriting-v*"]' in h and "handwriting-installer" in h
    assert "fetch_vlm_assets" not in p  # «Звірка» never packs the AI model
    assert not (ROOT / ".github" / "workflows" / "build-windows.yml").exists()


def test_publish_script_runs_on_the_windows_runner():
    # The Windows runner checks files out with CRLF unless told otherwise; bash can't run a CRLF
    # script ("bash\r: No such file"). LF is pinned, and the script is run through bash.
    attrs = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert re.search(r"^\*\.sh\s+text\s+eol=lf\s*$", attrs, re.M)
    for wf in (PASSPORT_WF, HANDWRITING_WF):
        assert "bash ../../scripts/publish_release.sh" in wf.read_text(encoding="utf-8"), wf.name


def test_passport_build_uses_a_current_inno_setup():
    # The .iss needs Inno 6.3+ (ArchitecturesAllowed=x64compatible); the runner's preinstalled one
    # is not pinned, so the build upgrades it as the 0.3.x builds did.
    wf = PASSPORT_WF.read_text(encoding="utf-8")
    assert "choco upgrade innosetup" in wf
    assert 'throw "ISCC.exe not found"' in wf
