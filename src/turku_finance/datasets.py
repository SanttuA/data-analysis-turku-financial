from __future__ import annotations

from pathlib import Path
from typing import Any

from turku_finance.config import load_metrics_config
from turku_finance.paths import PROCESSED_DIR, RAW_DIR, ensure_project_dirs
from turku_finance.provenance import read_json, sha256_file, utc_now_iso, write_json
from turku_finance.pxweb import parse_statistics_finland_rows
from turku_finance.schemas import FACT_COLUMNS, PROCESSED_TABLES, data_dictionary_rows, validate_fact_rows
from turku_finance.sources import load_ingest_manifest
from turku_finance.storage import write_csv, write_parquet


FACT_TABLES = {
    "municipal_finance_annual",
    "municipal_finance_quarterly",
    "budget_actuals",
    "purchase_invoices",
    "demographics",
    "tax_revenue",
    "hilma_notices",
    "model_features",
}


def build_processed_datasets(municipality_code: str = "853") -> dict[str, Any]:
    ensure_project_dirs()
    metrics_config = load_metrics_config()
    metrics = metrics_config.get("metrics", {})
    manifest = load_ingest_manifest()
    source_status = _source_status_rows(manifest)
    parsed_rows = parse_statistics_finland_rows(manifest, metrics, municipality_code)

    rows_by_table = {
        table_name: _actuals_or_gap_rows(
            table_name,
            metrics,
            source_status,
            municipality_code,
            parsed_rows.get(table_name, []),
        )
        for table_name in FACT_TABLES
    }

    validation_errors: dict[str, list[str]] = {}
    for table_name, rows in rows_by_table.items():
        errors = validate_fact_rows(rows)
        validation_errors[table_name] = errors
        write_parquet(PROCESSED_DIR / f"{table_name}.parquet", rows, FACT_COLUMNS)

    write_parquet(PROCESSED_DIR / "forecasts.parquet", [], _forecast_columns())
    write_parquet(PROCESSED_DIR / "backtests.parquet", [], _backtest_columns())
    write_csv(PROCESSED_DIR / "data_dictionary.csv", data_dictionary_rows())

    summary = {
        "built_at": utc_now_iso(),
        "municipality_code": municipality_code,
        "tables": sorted(PROCESSED_TABLES),
        "source_count": len(source_status),
        "actual_rows": sum(
            1 for rows in rows_by_table.values() for row in rows if row.get("value_type") == "actual"
        ),
        "validation_errors": validation_errors,
        "notes": "Official Statistics Finland PxWeb actual rows are parsed where available; unsupported tables keep explicit source-gap rows.",
    }
    write_json(PROCESSED_DIR / "build_summary.json", summary)
    return summary


def _actuals_or_gap_rows(
    table_name: str,
    metrics: dict[str, Any],
    source_status: list[dict[str, Any]],
    municipality_code: str,
    actual_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    metric_codes = _metrics_for_table(table_name, metrics)
    if not actual_rows:
        return _gap_rows_for_table(table_name, metrics, source_status, municipality_code)
    actual_metric_codes = {str(row.get("metric_code")) for row in actual_rows}
    missing_metric_codes = [metric_code for metric_code in metric_codes if metric_code not in actual_metric_codes]
    return actual_rows + _gap_rows_for_metric_codes(
        table_name,
        missing_metric_codes,
        metrics,
        source_status,
        municipality_code,
    )


def _source_status_rows(manifest: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if manifest:
        for item in manifest:
            path = Path(item["path"])
            provenance_hash = sha256_file(path) if path.exists() else item.get("content_sha256")
            rows.append({**item, "provenance_hash": provenance_hash})
        return rows

    discovery_path = RAW_DIR / "source_discovery" / "source_discovery.json"
    if discovery_path.exists():
        for item in read_json(discovery_path):
            rows.append(
                {
                    "source_id": item["source_id"],
                    "url": item["url"],
                    "status": item["status"],
                    "provenance_hash": item.get("content_sha256"),
                    "error": item.get("error"),
                }
            )
    return rows


def _gap_rows_for_table(
    table_name: str,
    metrics: dict[str, Any],
    source_status: list[dict[str, Any]],
    municipality_code: str,
) -> list[dict[str, Any]]:
    metric_codes = _metrics_for_table(table_name, metrics)
    if not metric_codes:
        metric_codes = ["source_status"]
    return _gap_rows_for_metric_codes(table_name, metric_codes, metrics, source_status, municipality_code)


def _gap_rows_for_metric_codes(
    table_name: str,
    metric_codes: list[str],
    metrics: dict[str, Any],
    source_status: list[dict[str, Any]],
    municipality_code: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    controlling_source = _first_ok_source(source_status)
    source_id = controlling_source.get("source_id", "not_ingested") if controlling_source else "not_ingested"
    source_url = controlling_source.get("url", "") if controlling_source else ""
    provenance_hash = controlling_source.get("provenance_hash") if controlling_source else None
    for metric_code in metric_codes:
        metric = metrics.get(metric_code, {})
        rows.append(
            {
                "source_id": source_id,
                "source_url": source_url,
                "municipality_code": municipality_code,
                "period": "",
                "frequency": _frequency_for_table(table_name),
                "metric_code": metric_code,
                "metric_name": metric.get("label", metric_code.replace("_", " ").title()),
                "value": None,
                "unit": metric.get("unit", ""),
                "value_type": "source_gap",
                "provenance_hash": provenance_hash,
                "missing_reason": _missing_reason(table_name, source_status),
                "notes": "Parser is ready but official structured values have not been extracted yet.",
            }
        )
    return rows


def _first_ok_source(source_status: list[dict[str, Any]]) -> dict[str, Any] | None:
    for row in source_status:
        if row.get("status") == "ok":
            return row
    return source_status[0] if source_status else None


def _missing_reason(table_name: str, source_status: list[dict[str, Any]]) -> str:
    if not source_status:
        return "source_not_ingested"
    failed = [row for row in source_status if row.get("status") != "ok"]
    if len(failed) == len(source_status):
        return "all_source_fetches_failed"
    if table_name == "purchase_invoices":
        return "official_city_of_turku_purchase_invoice_dataset_not_found_in_scoped_ckan_search"
    return "official_values_not_yet_parsed_from_raw_sources"


def _metrics_for_table(table_name: str, metrics: dict[str, Any]) -> list[str]:
    if table_name in {"municipal_finance_annual", "municipal_finance_quarterly"}:
        return [
            "operating_revenues",
            "operating_expenses",
            "personnel_costs",
            "service_purchases",
            "materials",
            "rents",
            "other_operating_costs",
            "operating_margin",
            "annual_margin",
            "tax_revenues",
            "municipal_income_tax",
            "corporate_tax_share",
            "property_tax",
            "central_government_transfers",
            "investments",
            "net_investments",
            "investment_cash_flow",
            "loan_stock",
            "debt_per_capita",
        ]
    if table_name == "budget_actuals":
        return ["operating_expenses", "tax_revenues", "investments", "loan_stock"]
    if table_name == "tax_revenue":
        return ["tax_revenues", "municipal_income_tax", "corporate_tax_share", "property_tax"]
    if table_name == "purchase_invoices":
        return ["operating_expenses"]
    if table_name == "demographics":
        return ["population", "employment", "employment_rate", "pupils_students"]
    if table_name == "hilma_notices":
        return ["investments"]
    if table_name == "model_features":
        return list(metrics)
    return []


def _frequency_for_table(table_name: str) -> str:
    if table_name.endswith("_quarterly"):
        return "quarterly"
    if table_name == "hilma_notices":
        return "irregular"
    return "annual"


def _forecast_columns() -> list[str]:
    return [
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


def _backtest_columns() -> list[str]:
    return [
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
