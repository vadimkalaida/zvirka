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
    for tag in ("handwriting-installer-0.5.0", "handwriting-channel"):
        assert not fnmatch(tag, "handwriting-v*"), tag  # a release must not start a build
    assert "publish_release.py publish" in wf


# ------------------------------------------------------------------ update variants


def _variants(iss: str) -> tuple[str, str]:
    """(full, update-only) text of the installer script: the #ifdef UpdateOnly branches."""
    full, upd, state = [], [], "both"
    for line in iss.splitlines():
        t = line.strip()
        if t == "#ifdef UpdateOnly":
            state = "upd"
        elif t == "#ifndef UpdateOnly":
            state = "full"
        elif t == "#else":
            state = {"upd": "full", "full": "upd"}[state]
        elif t == "#endif" and state != "both":
            state = "both"
        else:
            if state in ("both", "full"):
                full.append(line)
            if state in ("both", "upd"):
                upd.append(line)
    return "\n".join(full), "\n".join(upd)


def _deletes(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if ln.startswith("Type: filesandordirs"))


def test_update_only_installer_never_touches_the_model():
    full, upd = _variants(HANDWRITING_ISS.read_text(encoding="utf-8"))
    out = re.search(r"^OutputBaseFilename=(.+)$", upd, re.M).group(1)
    assert out.startswith("rukopys-update-")
    assert r'DestDir: "{app}\models"' not in upd  # no model files are installed
    assert r"{app}\models" not in _deletes(upd)  # ...and none is deleted
    assert r'Name: "{app}\_internal"' in _deletes(upd)
    # safety net: refuse (and reopen the old program) unless the same model is installed
    assert "InitializeSetup" in upd and "model_id.txt" in upd and "Inno Setup: App Path" in upd
    assert "{#ModelId}" in upd


def test_full_installer_replaces_the_model_and_records_its_id():
    full, _ = _variants(HANDWRITING_ISS.read_text(encoding="utf-8"))
    out = re.search(r"^OutputBaseFilename=(.+)$", full, re.M).group(1)
    assert out.startswith("rukopys-setup-")
    assert r'Name: "{app}\models"' in _deletes(full)
    assert r'DestDir: "{app}\models"' in full and "nocompression" in full
    assert "model_id.txt" in full and "{#ModelId}" in full
    assert "InitializeSetup" not in full


def test_installer_requires_the_model_id_define():
    iss = HANDWRITING_ISS.read_text(encoding="utf-8")
    assert "#ifndef ModelId" in iss and "#error" in iss


def test_installer_checks_the_same_model_files_the_program_loads():
    from rukopys import vlm

    iss = HANDWRITING_ISS.read_text(encoding="utf-8")
    assert vlm.MODEL_FILE in iss and vlm.MMPROJ_FILE in iss


def test_app_id_bare_matches_app_id():
    iss = HANDWRITING_ISS.read_text(encoding="utf-8")
    bare = re.search(r'#define AppIdBare "(.+)"', iss).group(1)
    assert _app_id(iss) == "{" + bare  # AppId doubles the leading brace


def test_silent_update_reopens_the_program_only_when_asked():
    for path in (PASSPORT_ISS, HANDWRITING_ISS):
        t = path.read_text(encoding="utf-8")
        assert "Check: WizardSilent and ShouldRelaunch" in t and "/RELAUNCH" in t
        assert "skipifsilent" in t  # a manual install still offers "launch"


def test_handwriting_workflow_builds_and_tests_both_installers():
    wf = HANDWRITING_WF.read_text(encoding="utf-8")
    assert "/DUpdateOnly" in wf and "/DModelId=" in wf
    assert "publish_release.py model-id" in wf
    assert (
        "rukopys-update-" in wf and "--self-test" in wf
    )  # program-only installer, over a full one
    assert "--model-id" in wf  # the manifest records which model the installer expects
    assert r"build\dist\rukopys\models" in wf  # the model is copied next to the exe


def test_over_install_step_proves_the_update_really_ran():
    wf = HANDWRITING_WF.read_text(encoding="utf-8")
    step = wf[wf.index("Program-only installer over a full install") :]
    assert step.count("-PassThru") >= 2 and step.count(".ExitCode") >= 2  # both installers succeed
    assert "stale.txt" in step  # a marker in _internal that only a real update removes
