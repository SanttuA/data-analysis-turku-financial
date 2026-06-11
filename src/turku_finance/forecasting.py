from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from math import sqrt
import os
from typing import Any

from turku_finance.config import load_modeling_config
from turku_finance.paths import OUTPUTS_DIR, PROCESSED_DIR, ensure_project_dirs
from turku_finance.provenance import utc_now_iso, write_json
from turku_finance.storage import read_parquet, write_csv, write_parquet


TRACK_METRICS = {
    "tax": ["tax_revenues", "municipal_income_tax", "corporate_tax_share", "property_tax"],
    "operating_expenditure": [
        "operating_expenses",
        "personnel_costs",
        "service_purchases",
        "materials",
        "rents",
        "other_operating_costs",
    ],
    "investment_debt": [
        "investments",
        "net_investments",
        "investment_cash_flow",
        "loan_stock",
        "debt_per_capita",
    ],
}

DEFAULT_MODELS = ("baseline_last_actual", "moving_average_3", "cagr_trend")

FORECAST_COLUMNS = [
    "track",
    "metric_code",
    "model",
    "scenario",
    "period",
    "quantile",
    "forecast_value",
    "unit",
    "status",
    "missing_reason",
    "generated_at",
]

BACKTEST_COLUMNS = [
    "track",
    "metric_code",
    "model",
    "test_period",
    "actual_value",
    "predicted_value",
    "mae",
    "rmse",
    "mape",
    "bias",
    "status",
    "missing_reason",
    "generated_at",
]


@dataclass(frozen=True)
class Observation:
    period: int
    value: float
    unit: str


def run_backtests(track: str = "all") -> list[dict[str, Any]]:
    ensure_project_dirs()
    observations = _load_observations()
    rows: list[dict[str, Any]] = []
    for track_name, metric_code in _selected_track_metrics(track):
        series = observations.get(metric_code, [])
        for model in DEFAULT_MODELS:
            model_rows = _rolling_model_backtest(track_name, metric_code, series, model)
            if model_rows:
                rows.extend(model_rows)
            else:
                rows.append(_backtest_gap_row(track_name, metric_code, model, "insufficient_history"))

    write_parquet(PROCESSED_DIR / "backtests.parquet", rows, BACKTEST_COLUMNS)
    write_csv(OUTPUTS_DIR / "backtests.csv", rows, BACKTEST_COLUMNS)
    write_json(OUTPUTS_DIR / "backtests_summary.json", _status_summary(rows))
    return rows


def run_forecasts(horizon: int, scenarios: list[str]) -> list[dict[str, Any]]:
    ensure_project_dirs()
    config = load_modeling_config()
    quantiles = config.get("defaults", {}).get("quantiles", [0.1, 0.5, 0.9])
    observations = _load_observations()
    rows: list[dict[str, Any]] = []
    generated_at = utc_now_iso()

    for track_name, metric_code in _selected_track_metrics("all"):
        series = observations.get(metric_code, [])
        if not series:
            for scenario in scenarios:
                for model in DEFAULT_MODELS:
                    rows.append(
                        _forecast_gap_row(
                            track_name,
                            metric_code,
                            model,
                            scenario,
                            "insufficient_history",
                            generated_at,
                        )
                    )
            continue
        for model in DEFAULT_MODELS:
            if not _model_has_history(series, model):
                for scenario in scenarios:
                    rows.append(
                        _forecast_gap_row(
                            track_name,
                            metric_code,
                            model,
                            scenario,
                            "insufficient_history",
                            generated_at,
                        )
                    )
                continue
            for scenario in scenarios:
                rows.extend(
                    _forecast_model_rows(
                        track_name,
                        metric_code,
                        series,
                        model,
                        scenario,
                        horizon,
                        quantiles,
                        _scenario_multiplier(config, scenario),
                        generated_at,
                    )
                )
        rows.extend(_chronos_status_rows(track_name, metric_code, series, scenarios, generated_at))

    write_parquet(PROCESSED_DIR / "forecasts.parquet", rows, FORECAST_COLUMNS)
    write_csv(OUTPUTS_DIR / "forecasts.csv", rows, FORECAST_COLUMNS)
    write_json(OUTPUTS_DIR / "forecasts_summary.json", _status_summary(rows))
    _write_svg_chart(rows)
    return rows


def _load_observations() -> dict[str, list[Observation]]:
    path = PROCESSED_DIR / "municipal_finance_annual.parquet"
    if not path.exists():
        return {}
    observations: dict[str, list[Observation]] = defaultdict(list)
    for row in read_parquet(path):
        if row.get("value") in (None, "") or row.get("value_type") not in {"actual", "budget"}:
            continue
        try:
            period = int(str(row.get("period"))[:4])
            value = float(row["value"])
        except (TypeError, ValueError):
            continue
        observations[str(row["metric_code"])].append(
            Observation(period=period, value=value, unit=str(row.get("unit") or ""))
        )
    for metric_code in observations:
        observations[metric_code].sort(key=lambda item: item.period)
    return observations


def _selected_track_metrics(track: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for track_name, metrics in TRACK_METRICS.items():
        if track not in {"all", track_name}:
            continue
        for metric_code in metrics:
            rows.append((track_name, metric_code))
    return rows


def _rolling_model_backtest(
    track_name: str, metric_code: str, series: list[Observation], model: str
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    generated_at = utc_now_iso()
    for index in range(1, len(series)):
        history = series[:index]
        predicted = _predict_next(history, model)
        if predicted is None:
            continue
        actual = series[index].value
        error = predicted - actual
        rows.append(
            {
                "track": track_name,
                "metric_code": metric_code,
                "model": model,
                "test_period": str(series[index].period),
                "actual_value": actual,
                "predicted_value": predicted,
                "mae": abs(error),
                "rmse": sqrt(error**2),
                "mape": abs(error / actual) if actual else None,
                "bias": error,
                "status": "ok",
                "missing_reason": "",
                "generated_at": generated_at,
            }
        )
    return rows


def _forecast_model_rows(
    track_name: str,
    metric_code: str,
    series: list[Observation],
    model: str,
    scenario: str,
    horizon: int,
    quantiles: list[float],
    scenario_multiplier: float,
    generated_at: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    last = series[-1]
    forecast_history = list(series)
    relative_error = _recent_relative_error(series)
    for step in range(1, horizon + 1):
        base_point = _predict_next(forecast_history, model)
        if base_point is None:
            break
        point = base_point * _scenario_factor(scenario_multiplier, step)
        for quantile in quantiles:
            rows.append(
                {
                    "track": track_name,
                    "metric_code": metric_code,
                    "model": model,
                    "scenario": scenario,
                    "period": str(last.period + step),
                    "quantile": str(quantile),
                    "forecast_value": _quantile_value(point, float(quantile), relative_error),
                    "unit": last.unit,
                    "status": "ok",
                    "missing_reason": "",
                    "generated_at": generated_at,
                }
            )
        forecast_history.append(Observation(period=last.period + step, value=base_point, unit=last.unit))
    return rows


def _predict_next(series: list[Observation], model: str) -> float | None:
    if model == "baseline_last_actual":
        return series[-1].value if series else None
    if model == "moving_average_3":
        if len(series) < 3:
            return None
        return sum(item.value for item in series[-3:]) / 3
    if model == "cagr_trend":
        if len(series) < 3:
            return None
        first = series[0]
        last = series[-1]
        if first.value <= 0 or last.value <= 0 or last.period <= first.period:
            return None
        annual_growth = (last.value / first.value) ** (1 / (last.period - first.period)) - 1
        return last.value * (1 + annual_growth)
    return None


def _model_has_history(series: list[Observation], model: str) -> bool:
    return _predict_next(series, model) is not None


def _recent_relative_error(series: list[Observation]) -> float:
    errors: list[float] = []
    for previous, current in zip(series, series[1:], strict=False):
        if current.value:
            errors.append(abs((current.value - previous.value) / current.value))
    return max(0.03, min(sum(errors[-3:]) / len(errors[-3:]), 0.35)) if errors else 0.08


def _quantile_value(point: float, quantile: float, relative_error: float) -> float:
    if quantile <= 0.1:
        return point * (1 - relative_error)
    if quantile >= 0.9:
        return point * (1 + relative_error)
    return point


def _scenario_multiplier(config: dict[str, Any], scenario: str) -> float:
    payload = config.get("scenarios", {}).get(scenario, {})
    factors = [
        payload.get("population_growth_multiplier", 1.0),
        payload.get("employment_growth_multiplier", 1.0),
        payload.get("tax_base_growth_multiplier", 1.0),
        payload.get("inflation_multiplier", 1.0),
        payload.get("investment_execution_rate", 1.0),
    ]
    return sum(float(factor) for factor in factors) / len(factors)


def _scenario_factor(scenario_multiplier: float, step: int) -> float:
    annual_adjustment = (scenario_multiplier - 1.0) * 0.10
    return (1.0 + annual_adjustment) ** step


def _forecast_gap_row(
    track: str,
    metric_code: str,
    model: str,
    scenario: str,
    missing_reason: str,
    generated_at: str,
) -> dict[str, Any]:
    return {
        "track": track,
        "metric_code": metric_code,
        "model": model,
        "scenario": scenario,
        "period": "",
        "quantile": "",
        "forecast_value": None,
        "unit": "",
        "status": "skipped",
        "missing_reason": missing_reason,
        "generated_at": generated_at,
    }


def _backtest_gap_row(track: str, metric_code: str, model: str, missing_reason: str) -> dict[str, Any]:
    return {
        "track": track,
        "metric_code": metric_code,
        "model": model,
        "test_period": "",
        "actual_value": None,
        "predicted_value": None,
        "mae": None,
        "rmse": None,
        "mape": None,
        "bias": None,
        "status": "skipped",
        "missing_reason": missing_reason,
        "generated_at": utc_now_iso(),
    }


def _chronos_status_rows(
    track: str,
    metric_code: str,
    series: list[Observation],
    scenarios: list[str],
    generated_at: str,
) -> list[dict[str, Any]]:
    if not os.environ.get("RUN_CHRONOS_TESTS"):
        return [
            _forecast_gap_row(
                track,
                metric_code,
                "chronos2",
                scenario,
                "chronos2_disabled_set_RUN_CHRONOS_TESTS_1_to_enable_runtime_check",
                generated_at,
            )
            for scenario in scenarios
        ]
    if len(series) < 8:
        return [
            _forecast_gap_row(track, metric_code, "chronos2", scenario, "insufficient_history", generated_at)
            for scenario in scenarios
        ]
    try:
        import chronos  # noqa: F401
    except Exception as exc:  # pragma: no cover - exercised only with optional dependency gate
        return [
            _forecast_gap_row(
                track,
                metric_code,
                "chronos2",
                scenario,
                f"chronos2_runtime_unavailable:{exc.__class__.__name__}",
                generated_at,
            )
            for scenario in scenarios
        ]
    return [
        _forecast_gap_row(
            track,
            metric_code,
            "chronos2",
            scenario,
            "chronos2_adapter_scaffolded_prediction_not_run_in_default_pipeline",
            generated_at,
        )
        for scenario in scenarios
    ]


def _status_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"row_count": len(rows), "statuses": {}}
    for row in rows:
        status = row.get("status", "unknown")
        summary["statuses"][status] = summary["statuses"].get(status, 0) + 1
    return summary


def _write_svg_chart(rows: list[dict[str, Any]]) -> None:
    ok_rows = _chart_rows(rows)
    path = OUTPUTS_DIR / "forecast_overview.svg"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not ok_rows:
        path.write_text(
            "<svg xmlns='http://www.w3.org/2000/svg' width='720' height='180'>"
            "<rect width='100%' height='100%' fill='white'/>"
            "<text x='24' y='90' font-family='Arial' font-size='16'>"
            "No forecast values available yet; run ingestion and parsing first."
            "</text></svg>\n",
            encoding="utf-8",
        )
        return
    labels = [str(row["metric_code"]) for row in ok_rows]
    values = [float(row["forecast_value"]) for row in ok_rows]
    max_value = max(values) if values else 1.0
    bars = []
    for index, (label, value) in enumerate(zip(labels, values, strict=True)):
        width = int(480 * value / max_value) if max_value else 0
        y = 28 + index * 28
        bars.append(f"<text x='20' y='{y + 15}' font-size='11'>{label}</text>")
        bars.append(f"<rect x='220' y='{y}' width='{width}' height='18' fill='#2364aa'/>")
        bars.append(f"<text x='{230 + width}' y='{y + 14}' font-size='10'>EUR {value / 1_000_000:.0f}M</text>")
    path.write_text(
        "<svg xmlns='http://www.w3.org/2000/svg' width='760' height='320'>"
        "<rect width='100%' height='100%' fill='white'/>"
        "<text x='20' y='20' font-family='Arial' font-size='16'>2025 baseline median forecast</text>"
        + "".join(bars)
        + "</svg>\n",
        encoding="utf-8",
    )


def _chart_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    metric_order = ["operating_expenses", "tax_revenues", "loan_stock", "investments", "net_investments"]
    model_order = ["cagr_trend", "moving_average_3", "baseline_last_actual"]
    selected: list[dict[str, Any]] = []
    for metric_code in metric_order:
        candidates = [
            row
            for row in rows
            if row.get("status") == "ok"
            and row.get("scenario") == "baseline"
            and row.get("quantile") == "0.5"
            and row.get("period") == "2025"
            and row.get("metric_code") == metric_code
            and row.get("unit") == "EUR"
            and row.get("forecast_value") is not None
            and float(row["forecast_value"]) >= 0
        ]
        for model in model_order:
            match = [row for row in candidates if row.get("model") == model]
            if match:
                selected.append(match[0])
                break
    return selected
