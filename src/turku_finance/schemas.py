from __future__ import annotations

from typing import Any


FACT_COLUMNS = [
    "source_id",
    "source_url",
    "municipality_code",
    "period",
    "frequency",
    "metric_code",
    "metric_name",
    "value",
    "unit",
    "value_type",
    "provenance_hash",
    "missing_reason",
    "notes",
]


PROCESSED_TABLES = [
    "municipal_finance_annual",
    "municipal_finance_quarterly",
    "budget_actuals",
    "purchase_invoices",
    "demographics",
    "tax_revenue",
    "hilma_notices",
    "model_features",
    "forecasts",
    "backtests",
]


def validate_fact_rows(rows: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    for index, row in enumerate(rows):
        missing_columns = [column for column in FACT_COLUMNS if column not in row]
        if missing_columns:
            errors.append(f"row {index}: missing columns {', '.join(missing_columns)}")
        has_value = row.get("value") not in (None, "")
        has_provenance = bool(row.get("provenance_hash"))
        has_missing_reason = bool(row.get("missing_reason"))
        if has_value and not has_provenance:
            errors.append(f"row {index}: value present without provenance_hash")
        if not has_value and not has_missing_reason:
            errors.append(f"row {index}: missing value must include missing_reason")
    return errors


def data_dictionary_rows() -> list[dict[str, str]]:
    descriptions = {
        "source_id": "Stable identifier for the source module or source dataset.",
        "source_url": "Official URL or endpoint used for the source record.",
        "municipality_code": "Finnish municipality code; Turku is 853.",
        "period": "Year, quarter, month, or date represented by the row.",
        "frequency": "annual, quarterly, monthly, daily, or irregular.",
        "metric_code": "Canonical metric identifier from configs/metrics.yml.",
        "metric_name": "English metric label.",
        "value": "Observed, budgeted, parsed, or forecast value; never invented.",
        "unit": "Measurement unit such as EUR or persons.",
        "value_type": "actual, budget, forecast, scenario, source_gap, or model_diagnostic.",
        "provenance_hash": "SHA-256 hash of the raw payload or upstream artifact.",
        "missing_reason": "Explicit reason when value is unavailable.",
        "notes": "Human-readable caveats or transformation notes.",
    }
    return [
        {"column": column, "description": descriptions[column], "required": "yes"}
        for column in FACT_COLUMNS
    ]
