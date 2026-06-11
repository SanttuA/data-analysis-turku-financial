from __future__ import annotations

from html import escape
from typing import Any

from turku_finance.config import load_sources_config
from turku_finance.paths import OUTPUTS_DIR, PROCESSED_DIR, REPORTS_DIR, ensure_project_dirs
from turku_finance.provenance import read_json, utc_now_iso, write_json
from turku_finance.storage import read_parquet


REPORT_METRICS = [
    "tax_revenues",
    "operating_expenses",
    "operating_margin",
    "annual_margin",
    "investments",
    "loan_stock",
    "debt_per_capita",
]


def build_report() -> dict[str, Any]:
    ensure_project_dirs()
    build_summary = _read_json_if_exists(PROCESSED_DIR / "build_summary.json")
    forecast_summary = _read_json_if_exists(OUTPUTS_DIR / "forecasts_summary.json")
    backtest_summary = _read_json_if_exists(OUTPUTS_DIR / "backtests_summary.json")
    source_manifest = _read_json_if_exists(PROCESSED_DIR.parent / "raw" / "ingest_manifest.json")
    actuals = _read_parquet_if_exists(PROCESSED_DIR / "municipal_finance_annual.parquet")
    forecasts = _read_parquet_if_exists(PROCESSED_DIR / "forecasts.parquet")
    backtests = _read_parquet_if_exists(PROCESSED_DIR / "backtests.parquet")
    analysis = _build_analysis(actuals, forecasts, backtests)

    report = {
        "generated_at": utc_now_iso(),
        "build_summary": build_summary,
        "forecast_summary": forecast_summary,
        "backtest_summary": backtest_summary,
        "analysis": analysis,
        "source_manifest_count": len(source_manifest) if isinstance(source_manifest, list) else 0,
        "actual_rows": sum(1 for row in actuals if row.get("value_type") == "actual"),
        "forecast_rows": len(forecasts),
        "backtest_rows": len(backtests),
    }
    write_json(REPORTS_DIR / "report_summary.json", report)
    write_json(OUTPUTS_DIR / "analysis_summary.json", analysis)
    _write_markdown_report(report, source_manifest, actuals, forecasts, backtests)
    _write_section_reports(report, source_manifest, forecasts, backtests)
    _write_html_report(report)
    return report


def _read_json_if_exists(path) -> Any:
    if not path.exists():
        return {}
    return read_json(path)


def _read_parquet_if_exists(path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return read_parquet(path)


def _write_markdown_report(
    report: dict[str, Any],
    source_manifest: Any,
    actuals: list[dict[str, Any]],
    forecasts: list[dict[str, Any]],
    backtests: list[dict[str, Any]],
) -> None:
    source_count = len(source_manifest) if isinstance(source_manifest, list) else 0
    analysis = report["analysis"]
    skipped_forecasts = sum(1 for row in forecasts if row.get("status") != "ok")
    skipped_backtests = sum(1 for row in backtests if row.get("status") != "ok")
    observed_window = analysis.get("observed_window", "n/a")
    latest_year = analysis.get("latest_year", "n/a")
    metric_rows = _markdown_metric_rows(analysis)
    best_model = analysis.get("best_backtest_model", {})
    best_model_text = (
        f"`{best_model.get('model')}` with average MAPE {_format_percent_unsigned(best_model.get('mape'))}"
        if best_model
        else "not available"
    )
    text = f"""# City of Turku Financial Forecast Report

Generated at: {report["generated_at"]}

## Executive Summary

- **The analysis now uses real official actuals.** The processed annual finance table contains {report["actual_rows"]} actual rows from Statistics Finland PxWeb, with observed finance history covering {observed_window}.
- **Turku's 2020 tax revenue was {_format_metric(analysis, "tax_revenues", "latest_value")}, while operating expenses were {_format_metric(analysis, "operating_expenses", "latest_value")}.** The 2015-2020 change was {_format_metric(analysis, "tax_revenues", "change_pct")} for tax revenue and {_format_metric(analysis, "operating_expenses", "change_pct")} for operating expenses.
- **The baseline 2025 model forecast for total tax revenue is {_format_metric(analysis, "tax_revenues", "forecast_2025")}.** Low and high scenarios are preserved in `outputs/forecasts.csv`.
- **Backtests are now analytical.** {best_model_text} is the best-performing model family across available target backtests in this run.

## Official Actuals Are Now Driving The Model

The table below shows latest observed values, observed-period change, and the 2025 baseline median forecast where the model can support it.

| Metric | Latest actual ({latest_year}) | Change over {observed_window} | 2025 baseline forecast |
|---|---:|---:|---:|
{metric_rows}

## Forecast And Backtest Coverage

- Forecast rows: {len(forecasts)} total, {len(forecasts) - skipped_forecasts} model rows and {skipped_forecasts} diagnostics.
- Backtest rows: {len(backtests)} total, {len(backtests) - skipped_backtests} model rows and {skipped_backtests} diagnostics.
- The unsupported `rents` and `pupils_students` fields remain explicit source gaps; no adjacent unofficial source is substituted.

## Model Notes

The current default model set is last actual, 3-year moving average, and CAGR trend. Chronos 2 remains a first-class optional model and is gated behind `RUN_CHRONOS_TESTS=1`; when unavailable or insufficient history exists, the pipeline writes explicit diagnostic rows instead of fallback guesses.

## Source Status

- Source fetch records: {source_count}
- Statistics Finland data queries: official PxWeb JSON-stat2 payloads for 2015-2020 financial statements, 2015-2020 key figures, and 1987-2025 municipal key figures.
- Remaining official-source issue: Kuntaliitto forecast URL returned HTTP 404 during this run and is kept as a documented gap.

## Reproducibility

```bash
UV_CACHE_DIR=.uv-cache uv sync
UV_CACHE_DIR=.uv-cache uv run pytest
UV_CACHE_DIR=.uv-cache uv run turku-finance source discover
UV_CACHE_DIR=.uv-cache uv run turku-finance ingest --source all --municipality 853
UV_CACHE_DIR=.uv-cache uv run turku-finance build-datasets
UV_CACHE_DIR=.uv-cache uv run turku-finance backtest --track all
UV_CACHE_DIR=.uv-cache uv run turku-finance forecast --horizon 5 --scenario baseline --scenario low --scenario high
UV_CACHE_DIR=.uv-cache uv run turku-finance report
```
"""
    (REPORTS_DIR / "turku_financial_report.md").write_text(text, encoding="utf-8")


def _write_section_reports(
    report: dict[str, Any],
    source_manifest: Any,
    forecasts: list[dict[str, Any]],
    backtests: list[dict[str, Any]],
) -> None:
    source_rows = source_manifest if isinstance(source_manifest, list) else []
    source_count = len(source_rows)
    failed_sources = [row for row in source_rows if row.get("status") != "ok"]
    skipped_forecasts = sum(1 for row in forecasts if row.get("status") != "ok")
    skipped_backtests = sum(1 for row in backtests if row.get("status") != "ok")
    analysis = report.get("analysis", {})

    executive_summary = f"""# Executive Summary

Generated at: {report["generated_at"]}

The Turku financial data workflow now parses official Statistics Finland actuals into analysis-ready tables. The observed finance window is {analysis.get("observed_window", "n/a")}; 2020 tax revenue was {_format_metric(analysis, "tax_revenues", "latest_value")} and the baseline 2025 tax revenue forecast is {_format_metric(analysis, "tax_revenues", "forecast_2025")}.

- Source fetch records: {source_count}
- Annual finance actual rows: {report.get("actual_rows", 0)}
- Forecast rows: {len(forecasts)}
- Backtest rows: {len(backtests)}
- Forecast diagnostic rows: {skipped_forecasts}
- Backtest diagnostic rows: {skipped_backtests}
"""
    (REPORTS_DIR / "executive_summary.md").write_text(executive_summary, encoding="utf-8")

    source_lines = [
        "# Source Notes",
        "",
        "Raw payloads are stored unchanged under `data/raw/` with metadata sidecars that record URL, query parameters, retrieval timestamp, content hash, license, and status.",
        "",
        "## Licence And Attribution",
        "",
    ]
    source_config = load_sources_config().get("sources", {})
    for source_id, payload in source_config.items():
        attribution = payload.get("attribution", payload.get("label", source_id))
        license_label = payload.get("license", "unknown")
        terms_url = payload.get("terms_url") or payload.get("license_url")
        suffix = f" ({terms_url})" if terms_url else ""
        source_lines.append(f"- `{source_id}`: {license_label}; {attribution}{suffix}")
    source_lines.extend(["", "## Retrieval Status", ""])
    for row in source_rows:
        error = f" - {row['error']}" if row.get("error") else ""
        source_lines.append(f"- `{row['source_id']}` / `{row['job']}`: {row['status']}{error}")
    if failed_sources:
        source_lines.extend(
            [
                "",
                "Failed official-source fetches remain documented as gaps. No replacement source is used unless it is explicitly added as an official source.",
            ]
        )
    (REPORTS_DIR / "source_notes.md").write_text("\n".join(source_lines) + "\n", encoding="utf-8")

    model_documentation = """# Model Documentation

## Tracks

- Tax revenue: municipal income tax, corporate tax share, property tax, and total tax revenue when official values are parsed.
- Operating expenditure: total operating expenditure and cost components where official values are available.
- Investment and debt: investments, loan stock, and debt per capita.

## Models

- Baseline models are always available when at least one actual value exists.
- Moving average, CAGR/trend, exponential smoothing, ARIMA/SARIMA, regularized regression, random forest, and gradient boosting are configured in `configs/modeling.yml` and remain dependent on data density and optional packages.
- Chronos 2 is first-class but optional through `chronos-forecasting>=2.2.2` and `amazon/chronos-2`. The workflow does not downgrade Python to run Chronos; unavailable runtime support is recorded as a diagnostic row.

## Backtest Metrics

Backtests write MAE, RMSE, MAPE where valid, bias, and period-level predicted versus actual values. Budget-vs-actual deviation can be added as soon as parsed budget and actual rows are both available for the same metric and period.
"""
    (REPORTS_DIR / "model_documentation.md").write_text(model_documentation, encoding="utf-8")


def _write_html_report(report: dict[str, Any]) -> None:
    analysis = report["analysis"]
    chart_path = OUTPUTS_DIR / "forecast_overview.svg"
    chart_html = chart_path.read_text(encoding="utf-8") if chart_path.exists() else ""
    metric_rows = _html_metric_rows(analysis)
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>City of Turku Financial Forecast Report</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 2rem; line-height: 1.5; color: #1f2933; max-width: 980px; }}
    h1, h2 {{ color: #12355b; }}
    code {{ background: #eef2f7; padding: 0.1rem 0.25rem; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0 1.5rem; }}
    th, td {{ border-bottom: 1px solid #d8e0ea; padding: 0.55rem 0.4rem; text-align: right; }}
    th:first-child, td:first-child {{ text-align: left; }}
    th {{ color: #334e68; font-size: 0.9rem; }}
    .summary {{ background: #f4f8fb; border-left: 4px solid #2364aa; padding: 1rem 1.1rem; }}
  </style>
</head>
<body>
  <h1>City of Turku Financial Forecast Report</h1>
  <p>Generated at: {report["generated_at"]}</p>
  <h2>Executive Summary</h2>
  <div class="summary">
    <p><strong>The report now uses official actuals.</strong> The annual finance dataset contains {report["actual_rows"]} actual rows, with observed finance history covering {escape(str(analysis.get("observed_window", "n/a")))}.</p>
    <p><strong>Latest observed position:</strong> 2020 tax revenue was {escape(_format_metric(analysis, "tax_revenues", "latest_value"))}; operating expenses were {escape(_format_metric(analysis, "operating_expenses", "latest_value"))}.</p>
  </div>
  <h2>Actuals And 2025 Baseline Forecast</h2>
  <table>
    <thead><tr><th>Metric</th><th>Latest actual</th><th>Observed change</th><th>2025 baseline forecast</th></tr></thead>
    <tbody>{metric_rows}</tbody>
  </table>
  <h2>Forecast Overview</h2>
  {chart_html}
  <h2>Coverage And Caveats</h2>
  <p>Forecast rows: {report["forecast_rows"]}; backtest rows: {report["backtest_rows"]}. Unsupported official fields remain explicit gaps, and the Kuntaliitto forecast URL returned HTTP 404 in this run.</p>
  <h2>Reproducibility</h2>
  <p>Run <code>UV_CACHE_DIR=.uv-cache uv run turku-finance report</code> after ingestion, dataset building, backtesting, and forecasting.</p>
</body>
</html>
"""
    (REPORTS_DIR / "turku_financial_report.html").write_text(html, encoding="utf-8")


def _build_analysis(
    actuals: list[dict[str, Any]],
    forecasts: list[dict[str, Any]],
    backtests: list[dict[str, Any]],
) -> dict[str, Any]:
    metric_payload: dict[str, Any] = {}
    actual_rows = [row for row in actuals if row.get("value_type") == "actual"]
    years = sorted({str(row.get("period")) for row in actual_rows if row.get("period")})
    for metric_code in REPORT_METRICS:
        series = _series(actual_rows, metric_code)
        if not series:
            continue
        first = series[0]
        latest = series[-1]
        metric_payload[metric_code] = {
            "metric_name": latest.get("metric_name", metric_code),
            "unit": latest.get("unit", ""),
            "first_year": first.get("period"),
            "first_value": first.get("value"),
            "latest_year": latest.get("period"),
            "latest_value": latest.get("value"),
            "change_abs": _number(latest.get("value")) - _number(first.get("value")),
            "change_pct": _pct_change(_number(first.get("value")), _number(latest.get("value"))),
            "forecast_2025": _forecast_value(forecasts, metric_code, "2025"),
        }
    return {
        "observed_window": f"{years[0]}-{years[-1]}" if years else "n/a",
        "latest_year": years[-1] if years else "n/a",
        "metrics": metric_payload,
        "best_backtest_model": _best_backtest_model(backtests),
    }


def _series(rows: list[dict[str, Any]], metric_code: str) -> list[dict[str, Any]]:
    series = [row for row in rows if row.get("metric_code") == metric_code and row.get("value") is not None]
    return sorted(series, key=lambda row: str(row.get("period")))


def _forecast_value(forecasts: list[dict[str, Any]], metric_code: str, period: str) -> float | None:
    priorities = ["cagr_trend", "moving_average_3", "baseline_last_actual"]
    for model in priorities:
        matches = [
            row
            for row in forecasts
            if row.get("metric_code") == metric_code
            and row.get("period") == period
            and row.get("scenario") == "baseline"
            and row.get("quantile") == "0.5"
            and row.get("model") == model
            and row.get("status") == "ok"
        ]
        if matches:
            return _number(matches[0].get("forecast_value"))
    return None


def _best_backtest_model(backtests: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[float]] = {}
    for row in backtests:
        if row.get("status") == "ok" and row.get("mape") is not None:
            grouped.setdefault(str(row["model"]), []).append(_number(row["mape"]))
    if not grouped:
        return {}
    model, values = min(grouped.items(), key=lambda item: sum(item[1]) / len(item[1]))
    return {"model": model, "mape": sum(values) / len(values), "rows": len(values)}


def _markdown_metric_rows(analysis: dict[str, Any]) -> str:
    rows = []
    for metric_code in REPORT_METRICS:
        metric = analysis.get("metrics", {}).get(metric_code)
        if not metric:
            continue
        rows.append(
            "| "
            + " | ".join(
                [
                    str(metric["metric_name"]),
                    _format_value(metric.get("latest_value"), metric.get("unit")),
                    _format_percent(metric.get("change_pct")),
                    _format_value(metric.get("forecast_2025"), metric.get("unit")),
                ]
            )
            + " |"
        )
    return "\n".join(rows)


def _html_metric_rows(analysis: dict[str, Any]) -> str:
    rows = []
    for metric_code in REPORT_METRICS:
        metric = analysis.get("metrics", {}).get(metric_code)
        if not metric:
            continue
        cells = [
            metric["metric_name"],
            _format_value(metric.get("latest_value"), metric.get("unit")),
            _format_percent(metric.get("change_pct")),
            _format_value(metric.get("forecast_2025"), metric.get("unit")),
        ]
        rows.append("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in cells) + "</tr>")
    return "".join(rows)


def _format_metric(analysis: dict[str, Any], metric_code: str, key: str) -> str:
    metric = analysis.get("metrics", {}).get(metric_code, {})
    if key.endswith("_pct"):
        return _format_percent(metric.get(key))
    return _format_value(metric.get(key), metric.get("unit"))


def _format_value(value: object, unit: object) -> str:
    if value is None:
        return "n/a"
    number = _number(value)
    if unit == "EUR":
        return f"EUR {number / 1_000_000:.1f}M"
    if unit == "EUR/person":
        return f"EUR {number:,.0f}/person"
    if unit == "%":
        return f"{number:.1f}%"
    if unit == "persons":
        return f"{number:,.0f}"
    return f"{number:,.1f}"


def _format_percent(value: object) -> str:
    if value is None:
        return "n/a"
    return f"{_number(value) * 100:+.1f}%"


def _format_percent_unsigned(value: object) -> str:
    if value is None:
        return "n/a"
    return f"{_number(value) * 100:.1f}%"


def _pct_change(first: float, latest: float) -> float | None:
    if not first:
        return None
    return (latest - first) / abs(first)


def _number(value: object) -> float:
    if value in (None, ""):
        return 0.0
    return float(value)
