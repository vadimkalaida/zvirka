"""«Звірка» installer and build: upgrades the old hub program in place, never packs the AI model.

The «Рукопис» side of these checks lives in packages/handwriting/tests/test_packaging.py.
"""

import re
import sys
from pathlib import Path

import pytest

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
    for tag in ("passport-installer-0.4.0", "handwriting-installer-0.4.0"):
        assert not any(fnmatch(tag, t) for t in triggers), tag  # a release must not start a build
    p = PASSPORT_WF.read_text(encoding="utf-8")
    assert 'tags: ["passport-v*"]' in p and "passport-installer" in p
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


# Runs the script under a POSIX bash with a fake `gh` first on PATH. On the Windows runner a bare
# "bash" from Python may be the WSL launcher, not Git Bash; there the workflow's own Git Bash step
# runs the real script instead.
posix_only = pytest.mark.skipif(sys.platform == "win32", reason="needs a POSIX bash + PATH")


def _publish(tmp_path, monkeypatch, size, part_bytes=None):
    """Run scripts/publish_release.sh on a fake installer; return the `gh` calls it made."""
    import os
    import stat
    import subprocess

    work = tmp_path / "installer"
    work.mkdir()
    with open(work / "zvirka-setup-0.4.0.exe", "wb") as f:
        f.truncate(size)  # sparse: no real disk use even for multi-GiB sizes
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$GH_CALLS"\n')
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    calls = tmp_path / "calls.txt"
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "GH_CALLS": str(calls),
           "GITHUB_SHA": "abc123"}  # fmt: skip
    if part_bytes:
        env["PUBLISH_PART_BYTES"] = str(part_bytes)
    script = ROOT / "scripts" / "publish_release.sh"
    subprocess.run(["bash", str(script), "zvirka-setup", "passport-installer", "Звірка"],
                   cwd=work, env=env, check=True, capture_output=True)  # fmt: skip
    create = [c for c in calls.read_text(encoding="utf-8").splitlines() if "release create" in c]
    assert len(create) == 1
    return create[0], sorted(p.name for p in work.iterdir())


@posix_only
def test_small_installer_is_published_as_a_plain_exe(tmp_path, monkeypatch):
    # «Звірка» is ~105 MB: one file the user can run, not a lone ".part-00" to rename.
    create, files = _publish(tmp_path, monkeypatch, 5 * 1024 * 1024)
    assert " zvirka-setup-0.4.0.exe zvirka-setup-0.4.0.exe.sha256 " in create
    assert ".part-" not in create and not any(".part-" in f for f in files)


@posix_only
def test_installer_over_the_release_file_limit_is_split(tmp_path, monkeypatch):
    # Same rule as the real 1900 MiB limit, scaled down so the test writes kilobytes, not GiB.
    create, files = _publish(tmp_path, monkeypatch, 3000, part_bytes=2000)
    assert "zvirka-setup-0.4.0.exe.part-00 zvirka-setup-0.4.0.exe.part-01" in create
    assert "cat zvirka-setup-0.4.0.exe.part-*" in create  # how to join them
