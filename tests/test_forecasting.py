from __future__ import annotations

from turku_finance.forecasting import run_backtests, run_forecasts
from turku_finance.paths import PROCESSED_DIR
from turku_finance.schemas import FACT_COLUMNS
from turku_finance.storage import read_parquet, write_parquet


def test_forecast_writes_gap_rows_without_history(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("turku_finance.forecasting.PROCESSED_DIR", tmp_path)
    monkeypatch.setattr("turku_finance.forecasting.OUTPUTS_DIR", tmp_path)
    rows = run_forecasts(2, ["baseline"])
    assert rows
    assert {row["status"] for row in rows} == {"skipped"}


def test_backtest_uses_last_actual_baseline(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("turku_finance.forecasting.PROCESSED_DIR", tmp_path)
    monkeypatch.setattr("turku_finance.forecasting.OUTPUTS_DIR", tmp_path)
    rows = []
    for year, value in [(2020, 100.0), (2021, 110.0), (2022, 121.0)]:
        row = {column: "" for column in FACT_COLUMNS}
        row.update(
            {
                "period": str(year),
                "metric_code": "tax_revenues",
                "value": value,
                "unit": "EUR",
                "value_type": "actual",
                "provenance_hash": "hash",
            }
        )
        rows.append(row)
    write_parquet(tmp_path / "municipal_finance_annual.parquet", rows, FACT_COLUMNS)
    backtests = run_backtests("tax")
    ok_rows = [row for row in backtests if row["status"] == "ok"]
    assert len(ok_rows) == 2
    assert ok_rows[0]["predicted_value"] == 100.0
    assert read_parquet(tmp_path / "backtests.parquet")


def test_processed_dir_constant_is_importable() -> None:
    assert PROCESSED_DIR.name == "processed"
