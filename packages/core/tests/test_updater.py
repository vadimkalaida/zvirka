import pytest
from update_fixtures import (
    PUB,
    RK_050,
    ZV_050,
    make_manifest,
    make_rukopys_manifest,
    serve,
    sign,
    write_models,
)

from zvirka_core import updater
from zvirka_core.updater import UpdateError, check, choose_package, parse_manifest


@pytest.fixture(autouse=True)
def test_key(monkeypatch):
    monkeypatch.setattr(updater, "public_key_hex", lambda: PUB)


def test_newer_signed_manifest_is_offered():
    m = check(ZV_050, fetch=serve(make_manifest(version="0.5.1")))
    assert m.version == "0.5.1" and m.full.name == "zvirka-setup-0.5.1.exe"


def test_same_or_older_version_is_not_offered():
    assert check(ZV_050, fetch=serve(make_manifest(version="0.5.0"))) is None


def test_missing_channel_means_no_updates_yet():
    assert check(ZV_050, fetch=lambda url: None) is None


def test_tampered_manifest_is_refused():
    data = make_manifest(version="0.5.1")
    with pytest.raises(UpdateError) as e:
        check(ZV_050, fetch=serve(data.replace(b"0.5.1", b"0.5.2"), sign(data)))
    assert e.value.kind == "bad_signature"


def test_manifest_for_the_other_program_is_refused():
    with pytest.raises(UpdateError) as e:
        check(ZV_050, fetch=serve(make_manifest(program="rukopys", version="0.5.1")))
    assert e.value.kind == "bad_manifest"


def test_plain_http_part_url_is_refused():
    with pytest.raises(UpdateError):
        parse_manifest(make_manifest(full_url="http://github.com/x.exe"), "zvirka")


def test_small_update_only_when_installed_model_matches(tmp_path):
    m = parse_manifest(make_rukopys_manifest(model_id="66358cb18bb6"), "rukopys")
    assert choose_package(m, RK_050, None) is m.full  # not installed (dev)
    write_models(tmp_path, model_id="66358cb18bb6")
    assert choose_package(m, RK_050, tmp_path) is m.update
    write_models(tmp_path, model_id="000000000000")
    assert choose_package(m, RK_050, tmp_path) is m.full  # model changed


def test_zvirka_always_gets_the_full_installer(tmp_path):
    m = parse_manifest(make_manifest(version="0.5.1"), "zvirka")
    assert choose_package(m, ZV_050, tmp_path) is m.full
