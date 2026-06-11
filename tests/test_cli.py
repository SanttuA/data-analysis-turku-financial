from __future__ import annotations

from turku_finance.cli import main


def test_cli_build_datasets(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("turku_finance.datasets.PROCESSED_DIR", tmp_path / "processed")
    monkeypatch.setattr("turku_finance.datasets.RAW_DIR", tmp_path / "raw")
    assert main(["build-datasets", "--municipality", "853"]) == 0
