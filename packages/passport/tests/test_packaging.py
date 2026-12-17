"""«Звірка» installer and build: upgrades the old hub program in place, never packs the AI model.

The «Рукопис» side of these checks lives in packages/handwriting/tests/test_packaging.py.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PASSPORT_ISS = ROOT / "packages" / "passport" / "packaging" / "installer.iss"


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


PASSPORT_WF = ROOT / ".github" / "workflows" / "build-passport.yml"
HANDWRITING_WF = ROOT / ".github" / "workflows" / "build-handwriting.yml"


def test_release_tags_do_not_trigger_builds():
    from fnmatch import fnmatch

    triggers = ["passport-v*", "handwriting-v*"]
    for tag in ("passport-installer-0.5.0", "handwriting-installer-0.5.0", "passport-channel",
                "handwriting-channel"):  # fmt: skip
        assert not any(fnmatch(tag, t) for t in triggers), tag  # a release must not start a build
    p = PASSPORT_WF.read_text(encoding="utf-8")
    assert 'tags: ["passport-v*"]' in p and "passport-installer" in p
    assert "fetch_vlm_assets" not in p  # «Звірка» never packs the AI model
    assert not (ROOT / ".github" / "workflows" / "build-windows.yml").exists()


def test_both_workflows_publish_signed_update_channels():
    for wf, channel, program in ((PASSPORT_WF, "passport", "zvirka"),
                                 (HANDWRITING_WF, "handwriting", "rukopys")):  # fmt: skip
        t = wf.read_text(encoding="utf-8")
        assert "publish_release.py publish" in t, wf.name
        assert f"--program {program}" in t and f"--channel {channel}" in t, wf.name
        assert "secrets.UPDATE_SIGNING_KEY" in t, wf.name
        assert "--prerelease" not in t and "publish_release.sh" not in t, wf.name
        assert "force:" in t and "inputs.force" in t, wf.name  # republish the same version


def test_old_shell_publisher_is_gone():
    assert not (ROOT / "scripts" / "publish_release.sh").exists()


def test_passport_build_uses_a_current_inno_setup():
    # The .iss needs Inno 6.3+ (ArchitecturesAllowed=x64compatible); the runner's preinstalled one
    # is not pinned, so the build upgrades it as the 0.3.x builds did.
    wf = PASSPORT_WF.read_text(encoding="utf-8")
    assert "choco upgrade innosetup" in wf
    assert 'throw "ISCC.exe not found"' in wf
