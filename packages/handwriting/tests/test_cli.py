import sys

from rukopys import cli, vlm


def test_rukopys_selftest_passes(monkeypatch, capsys):
    monkeypatch.setattr(vlm, "locate", lambda: object())  # model presence is checked, not run
    assert cli.main(["--self-test"]) == 0
    assert "OK" in capsys.readouterr().out


def test_rukopys_selftest_fails_without_ai_model(monkeypatch, capsys):
    monkeypatch.setattr(vlm, "locate", lambda: None)
    assert cli.main(["--self-test"]) == 1
    assert "FAILED" in capsys.readouterr().out


def test_rukopys_cli_prints_text(fixture_image_path, capsys):
    assert cli.main([str(fixture_image_path("handwriting_sample.png"))]) == 0
    assert "Шевченка" in capsys.readouterr().out


def test_rukopys_cli_runs_offline(no_network, fixture_image_path, capsys):
    # «Рукопис» never talks to the network, even with its AI mode compiled in.
    assert cli.main([str(fixture_image_path("handwriting_sample.png"))]) == 0
    assert "Шевченка" in capsys.readouterr().out
    for mod in ("requests", "httpx", "urllib3", "aiohttp"):
        assert mod not in sys.modules, f"{mod} imported — possible network code path"
