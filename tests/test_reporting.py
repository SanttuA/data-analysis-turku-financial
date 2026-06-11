from __future__ import annotations

from turku_finance.reporting import build_report


def test_report_writes_section_files(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("turku_finance.reporting.PROCESSED_DIR", tmp_path / "processed")
    monkeypatch.setattr("turku_finance.reporting.OUTPUTS_DIR", tmp_path / "outputs")
    monkeypatch.setattr("turku_finance.reporting.REPORTS_DIR", tmp_path / "reports")

    report = build_report()

    assert report["forecast_rows"] == 0
    assert (tmp_path / "reports" / "executive_summary.md").exists()
    assert (tmp_path / "reports" / "source_notes.md").exists()
    assert (tmp_path / "reports" / "model_documentation.md").exists()
