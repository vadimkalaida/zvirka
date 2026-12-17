"""scripts/publish_release.py: model id, signed manifest, newer-version rule, publishing steps."""

import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest
from update_fixtures import make_manifest

from zvirka_core import updater

ROOT = Path(__file__).resolve().parents[3]
VLM_ASSETS = ROOT / "packages" / "handwriting" / "packaging" / "vlm_assets.json"
CORE_DATA = ROOT / "packages" / "core" / "src" / "zvirka_core" / "data"

_spec = importlib.util.spec_from_file_location(
    "publish_release", ROOT / "scripts/publish_release.py"
)
script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(script)


def sparse(path: Path, size: int) -> Path:
    with open(path, "wb") as f:
        f.truncate(size)  # no real disk use
    return path


def test_model_id_matches_the_spec():
    assets = json.loads(VLM_ASSETS.read_text(encoding="utf-8"))
    joined = "".join(f["sha256"] for f in assets["model"]["files"])
    assert script.model_id(VLM_ASSETS) == hashlib.sha256(joined.encode()).hexdigest()[:12]


def test_built_manifest_round_trips_through_the_app(tmp_path):
    full = script.split_if_needed(sparse(tmp_path / "rukopys-setup-0.5.0.exe", 3000), 2000)
    upd = [sparse(tmp_path / "rukopys-update-0.5.0.exe", 500)]
    data = script.build_manifest(
        "rukopys", "0.5.0", "handwriting-installer-0.5.0", "vadimkalaida/zvirka", "abc",
        "Що нового", full, upd, "66358cb18bb6",
    )  # fmt: skip
    priv, pub = script.make_key()
    assert updater.verify_signature(data, script.sign(data, priv), pub)
    m = updater.parse_manifest(data, "rukopys")
    assert [p.url.rsplit("/", 1)[1] for p in m.full.parts] == [
        "rukopys-setup-0.5.0.exe.part-00",
        "rukopys-setup-0.5.0.exe.part-01",
    ]
    assert m.full.name == "rukopys-setup-0.5.0.exe"
    assert m.full.size == 3000 and m.update.size == 500 and m.model_id == "66358cb18bb6"
    assert m.full.sha256 == hashlib.sha256(b"\0" * 3000).hexdigest()  # of the JOINED file


def test_signature_does_not_verify_with_another_key():
    data = b"x"
    priv, _ = script.make_key()
    _, other_pub = script.make_key()
    assert not updater.verify_signature(data, script.sign(data, priv), other_pub)


def test_same_or_older_version_is_not_published_unless_forced():
    cur = make_manifest(version="0.5.0")
    assert not script.is_publishable(cur, "0.5.0", force=False)
    assert not script.is_publishable(cur, "0.4.9", force=False)
    assert script.is_publishable(cur, "0.5.1", force=False)
    assert script.is_publishable(cur, "0.5.0", force=True)
    assert script.is_publishable(None, "0.5.0", force=False)
    assert script.is_publishable(b"not json", "0.5.0", force=False)  # a broken channel can't block


def test_changes_file_must_start_with_this_version(tmp_path):
    f = tmp_path / "CHANGES_uk.txt"
    f.write_text("## 0.5.0\nПерше.\nДруге.\n\n## 0.4.0\nСтаре.\n", encoding="utf-8")
    assert script.top_changes(f, "0.5.0") == "Перше.\nДруге."
    with pytest.raises(SystemExit):
        script.top_changes(f, "0.5.1")


class FakeGh:
    """Records every command; `gh release download` returns `current` (or fails)."""

    def __init__(self, current: bytes | None = None, channel_exists: bool = False):
        self.calls: list[list[str]] = []
        self.current, self.channel_exists = current, channel_exists

    def __call__(self, cmd, **kw):
        self.calls.append(list(cmd))
        if cmd[:3] == ["gh", "release", "download"]:
            if self.current is None:
                return subprocess.CompletedProcess(cmd, 1, b"", b"not found")
            return subprocess.CompletedProcess(cmd, 0, self.current, b"")
        if cmd[:3] == ["gh", "release", "view"]:
            return subprocess.CompletedProcess(cmd, 0 if self.channel_exists else 1, b"", b"")
        return subprocess.CompletedProcess(cmd, 0, b"", b"")


def run_publish(tmp_path, gh, *, program="zvirka", size=5 * 1024 * 1024, part=None, update=False,
                force=False, version="0.5.0"):  # fmt: skip
    work = tmp_path / "installer"
    work.mkdir(exist_ok=True)
    sparse(work / f"{program}-setup-{version}.exe", size)
    if update:
        sparse(work / f"{program}-update-{version}.exe", 500)
    changes = tmp_path / "CHANGES_uk.txt"
    changes.write_text(f"## {version}\nНове.\n", encoding="utf-8")
    priv, pub = script.make_key()
    script.publish(
        program=program, channel="passport" if program == "zvirka" else "handwriting",
        tag_prefix="passport-installer" if program == "zvirka" else "handwriting-installer",
        title="«Звірка»", changes=changes, model_id="66358cb18bb6" if update else None,
        force=force, repo="vadimkalaida/zvirka", sha="abc123", private_key=priv, workdir=work,
        part_bytes=part, run=gh,
    )  # fmt: skip
    return pub, work


def _create(gh):
    return next(
        c for c in gh.calls if c[:3] == ["gh", "release", "create"] and "-channel" not in c[3]
    )


def test_publish_creates_a_normal_release_and_updates_the_channel(tmp_path):
    gh = FakeGh()
    run_publish(tmp_path, gh)
    create = _create(gh)
    assert "--prerelease" not in create
    assert create[3] == "passport-installer-0.5.0"
    assert ["gh", "release", "upload", "passport-channel", "latest.json", "latest.json.sig",
            "--clobber"] in gh.calls  # fmt: skip
    # the versioned release exists before the channel manifest points at it
    order = [c[2] for c in gh.calls if c[:2] == ["gh", "release"]]
    assert order.index("create") < order.index("upload")


def test_published_manifest_verifies_and_matches_the_files(tmp_path):
    gh = FakeGh()
    pub, work = run_publish(tmp_path, gh)
    data = (work / "latest.json").read_bytes()
    assert updater.verify_signature(data, (work / "latest.json.sig").read_text(), pub)
    m = updater.parse_manifest(data, "zvirka")
    assert m.version == "0.5.0" and m.notes == "Нове." and m.update is None


def test_rukopys_publish_includes_the_program_only_installer(tmp_path):
    gh = FakeGh()
    pub, work = run_publish(tmp_path, gh, program="rukopys", update=True)
    m = updater.parse_manifest((work / "latest.json").read_bytes(), "rukopys")
    assert m.update.name == "rukopys-update-0.5.0.exe" and m.model_id == "66358cb18bb6"
    assert "rukopys-update-0.5.0.exe" in _create(gh)


def test_small_installer_is_published_as_a_plain_exe(tmp_path):
    # «Звірка» is ~105 MB: one file the user can run, not a lone ".part-00" to rename.
    gh = FakeGh()
    _, work = run_publish(tmp_path, gh)
    create = " ".join(_create(gh))
    assert " zvirka-setup-0.5.0.exe zvirka-setup-0.5.0.exe.sha256" in create
    assert ".part-" not in create and not any(".part-" in p.name for p in work.iterdir())


def test_installer_over_the_release_file_limit_is_split(tmp_path):
    # Same rule as the real 1900 MiB limit, scaled down so the test writes kilobytes, not GiB.
    gh = FakeGh()
    run_publish(tmp_path, gh, size=3000, part=2000)
    create = " ".join(_create(gh))
    assert (
        "zvirka-setup-0.5.0.exe.part-00 " in create and "zvirka-setup-0.5.0.exe.part-01" in create
    )
    assert "cat zvirka-setup-0.5.0.exe.part-*" in create  # how to join them by hand


def test_same_version_is_refused_without_force_and_nothing_is_published(tmp_path):
    gh = FakeGh(current=make_manifest(version="0.5.0"))
    with pytest.raises(SystemExit):
        run_publish(tmp_path, gh)
    assert not any(c[:3] == ["gh", "release", "create"] for c in gh.calls)
    run_publish(tmp_path, FakeGh(current=make_manifest(version="0.5.0")), force=True)


def test_channel_release_is_created_once_if_missing(tmp_path):
    gh = FakeGh(channel_exists=False)
    run_publish(tmp_path, gh)
    assert any(c[:4] == ["gh", "release", "create", "passport-channel"] for c in gh.calls)
    gh2 = FakeGh(channel_exists=True)
    run_publish(tmp_path / "again", gh2) if (tmp_path / "again").mkdir() is None else None
    assert not any(c[:4] == ["gh", "release", "create", "passport-channel"] for c in gh2.calls)


def test_public_key_is_a_real_key():
    key = (CORE_DATA / "update_public_key.txt").read_text().strip()
    assert re.fullmatch(r"[0-9a-f]{64}", key)
