from __future__ import annotations

from pathlib import Path
from typing import Any

from turku_finance.provenance import read_json, sha256_file


FINANCIAL_STATEMENT_TABLES = {
    "2015": "011_kta_11_2015.px",
    "2016": "010_kta_11_2016.px",
    "2017": "009_kta_11_2017.px",
    "2018": "008_kta_11_2018.px",
    "2019": "007_kta_11_2019.px",
    "2020": "006_kta_11_2020.px",
}

KEY_FIGURE_TABLES = {
    "2015": "011_kta_19_2015.px",
    "2016": "010_kta_19_2016.px",
    "2017": "009_kta_19_2017.px",
    "2018": "008_kta_19_2018.px",
    "2019": "007_kta_19_2019.px",
    "2020": "006_kta_19_2020.px",
}

FINANCIAL_STATEMENT_METRICS = {
    "operating_revenues": "toimintatuotot",
    "operating_expenses": "toimintakulut",
    "personnel_costs": "henkilostokulut",
    "service_purchases": "palvelujen_ostot",
    "materials": "aineet_tarvikkeet_tavarat",
    "other_operating_costs": "muut_toimintakulut",
    "operating_margin": "toimintakate",
    "tax_revenues": "verotulot",
    "municipal_income_tax": "kunnan_tulovero",
    "corporate_tax_share": "osuus_yhteisoveron_tuotosta",
    "property_tax": "muut_verotulot",
    "central_government_transfers": "valtionosuudet",
    "annual_margin": "vuosikate",
    "investments": "investointimenot",
    "investment_cash_flow": "investointien_rahavirta",
}

KEY_FIGURE_METRICS = {
    "net_investments": "inv_omahankintamen",
    "loan_stock": "lainakanta_eur",
    "debt_per_capita": "lainakanta_asuk",
}

DEMOGRAPHIC_METRICS = {
    "population": "M411",
    "employment": "M137",
    "employment_rate": "M536",
}


def pxweb_data_jobs(base_url: str, municipality_code: str) -> list[dict[str, Any]]:
    base = base_url.rstrip("/")
    jobs: list[dict[str, Any]] = []

    for year, table_id in FINANCIAL_STATEMENT_TABLES.items():
        metric_values = list(FINANCIAL_STATEMENT_METRICS.values())
        jobs.append(
            {
                "name": f"finance_statement_{year}",
                "url": (
                    f"{base}/Kuntien_talous_ja_toiminta/Kunnat/"
                    f"1._Ulkoiset_tilinpaatoslaskelmat/{table_id}"
                ),
                "method": "POST",
                "json_body": _pxweb_query(
                    municipality_code,
                    "Alue",
                    "Tilinpäätöserä",
                    metric_values,
                    [year],
                ),
                "suffix": "json",
                "notes": "Official Statistics Finland municipal financial statement data.",
            }
        )

    for year, table_id in KEY_FIGURE_TABLES.items():
        metric_values = list(KEY_FIGURE_METRICS.values())
        jobs.append(
            {
                "name": f"key_figures_{year}",
                "url": f"{base}/Kuntien_talous_ja_toiminta/Kunnat/9._Tunnusluvut/{table_id}",
                "method": "POST",
                "json_body": _pxweb_query(
                    municipality_code,
                    "Alue",
                    "Tunnusluku",
                    metric_values,
                    [year],
                ),
                "suffix": "json",
                "notes": "Official Statistics Finland municipal key figures.",
            }
        )

    jobs.append(
        {
            "name": "demographics_time_series",
            "url": f"{base}/Kuntien_avainluvut/uusin/kuntien_avainluvut_aikasarja.px",
            "method": "POST",
            "json_body": _pxweb_query(
                f"KU{municipality_code}",
                "Alue",
                "Tiedot",
                list(DEMOGRAPHIC_METRICS.values()),
                ["*"],
                year_filter="all",
            ),
            "suffix": "json",
            "notes": "Official Statistics Finland municipal key figures time series.",
        }
    )
    return jobs


def parse_statistics_finland_rows(
    manifest: list[dict[str, Any]],
    metrics: dict[str, Any],
    municipality_code: str,
) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {
        "municipal_finance_annual": [],
        "tax_revenue": [],
        "budget_actuals": [],
        "demographics": [],
        "model_features": [],
    }
    for item in manifest:
        if item.get("source_id") != "statistics_finland_pxweb" or item.get("status") != "ok":
            continue
        path = Path(str(item["path"]))
        if not path.exists():
            continue
        job = str(item.get("job", ""))
        if job.startswith("finance_statement_"):
            parsed = _parse_metric_payload(
                path,
                item,
                metrics,
                municipality_code,
                dimension_id="Tilinpäätöserä",
                code_to_metric=_invert(FINANCIAL_STATEMENT_METRICS),
            )
            rows["municipal_finance_annual"].extend(parsed)
            rows["budget_actuals"].extend(
                row for row in parsed if row["metric_code"] in {"operating_expenses", "tax_revenues", "investments"}
            )
            rows["tax_revenue"].extend(
                row
                for row in parsed
                if row["metric_code"]
                in {"tax_revenues", "municipal_income_tax", "corporate_tax_share", "property_tax"}
            )
            rows["model_features"].extend(parsed)
        elif job.startswith("key_figures_"):
            parsed = _parse_metric_payload(
                path,
                item,
                metrics,
                municipality_code,
                dimension_id="Tunnusluku",
                code_to_metric=_invert(KEY_FIGURE_METRICS),
            )
            rows["municipal_finance_annual"].extend(parsed)
            rows["model_features"].extend(parsed)
        elif job == "demographics_time_series":
            parsed = _parse_metric_payload(
                path,
                item,
                metrics,
                municipality_code,
                dimension_id="Tiedot",
                code_to_metric=_invert(DEMOGRAPHIC_METRICS),
            )
            rows["demographics"].extend(parsed)
            rows["model_features"].extend(parsed)
    return rows


def _pxweb_query(
    area_value: str,
    area_code: str,
    metric_code: str,
    metric_values: list[str],
    years: list[str],
    *,
    year_filter: str = "item",
) -> dict[str, Any]:
    return {
        "query": [
            {"code": area_code, "selection": {"filter": "item", "values": [area_value]}},
            {"code": metric_code, "selection": {"filter": "item", "values": metric_values}},
            {"code": "Vuosi", "selection": {"filter": year_filter, "values": years}},
        ],
        "response": {"format": "JSON-stat2"},
    }


def _parse_metric_payload(
    path: Path,
    manifest_item: dict[str, Any],
    metrics: dict[str, Any],
    municipality_code: str,
    *,
    dimension_id: str,
    code_to_metric: dict[str, str],
) -> list[dict[str, Any]]:
    payload = read_json(path)
    provenance_hash = sha256_file(path)
    rows: list[dict[str, Any]] = []
    for point in _iter_jsonstat_points(payload):
        source_metric_code = point["codes"].get(dimension_id)
        metric_code = code_to_metric.get(str(source_metric_code))
        if not metric_code:
            continue
        raw_value = point["value"]
        if raw_value is None:
            continue
        metric = metrics.get(metric_code, {})
        target_unit = metric.get("unit", point.get("unit") or "")
        rows.append(
            {
                "source_id": manifest_item["source_id"],
                "source_url": manifest_item.get("url", ""),
                "municipality_code": municipality_code,
                "period": str(point["codes"].get("Vuosi", "")),
                "frequency": "annual",
                "metric_code": metric_code,
                "metric_name": metric.get("label", point["labels"].get(dimension_id, metric_code)),
                "value": _normalize_value(float(raw_value), str(point.get("unit") or ""), str(target_unit)),
                "unit": target_unit,
                "value_type": "actual",
                "provenance_hash": provenance_hash,
                "missing_reason": "",
                "notes": (
                    f"{payload.get('source', 'Statistics Finland')}: "
                    f"{payload.get('label', '')}; source field "
                    f"{source_metric_code} = {point['labels'].get(dimension_id, '')}; "
                    f"source unit {point.get('unit') or 'not specified'}."
                ),
            }
        )
    return rows


def _iter_jsonstat_points(payload: dict[str, Any]) -> list[dict[str, Any]]:
    ids = payload.get("id", [])
    sizes = payload.get("size", [])
    values = payload.get("value", [])
    ordered_codes = [_ordered_dimension_codes(payload, dimension_id) for dimension_id in ids]
    points: list[dict[str, Any]] = []
    for linear_index, value in enumerate(values):
        coordinates = _coordinates(linear_index, sizes)
        codes = {dimension_id: ordered_codes[index][coordinate] for index, (dimension_id, coordinate) in enumerate(zip(ids, coordinates, strict=True))}
        labels = {
            dimension_id: _dimension_label(payload, dimension_id, code)
            for dimension_id, code in codes.items()
        }
        points.append(
            {
                "codes": codes,
                "labels": labels,
                "value": value,
                "unit": _point_unit(payload, codes),
            }
        )
    return points


def _ordered_dimension_codes(payload: dict[str, Any], dimension_id: str) -> list[str]:
    category = payload["dimension"][dimension_id]["category"]
    index_payload = category["index"]
    if isinstance(index_payload, dict):
        return [code for code, _ in sorted(index_payload.items(), key=lambda item: item[1])]
    labels = category.get("label", {})
    return [code for code, _ in sorted(labels.items(), key=lambda item: index_payload.index(item[0]))]


def _coordinates(linear_index: int, sizes: list[int]) -> list[int]:
    coordinates = [0] * len(sizes)
    remaining = linear_index
    for index in range(len(sizes) - 1, -1, -1):
        size = sizes[index]
        coordinates[index] = remaining % size
        remaining //= size
    return coordinates


def _dimension_label(payload: dict[str, Any], dimension_id: str, code: str) -> str:
    return str(payload["dimension"][dimension_id]["category"].get("label", {}).get(code, code))


def _point_unit(payload: dict[str, Any], codes: dict[str, str]) -> str:
    for dimension_id, code in codes.items():
        unit = payload["dimension"][dimension_id]["category"].get("unit", {}).get(code)
        if unit and unit.get("base"):
            return str(unit["base"])
    for dimension in payload.get("dimension", {}).values():
        units = dimension.get("category", {}).get("unit", {})
        for unit in units.values():
            if unit.get("base"):
                return str(unit["base"])
    return ""


def _normalize_value(value: float, source_unit: str, target_unit: str) -> float:
    source = source_unit.replace("\xa0", " ").lower()
    if "euro" in source and ("1000" in source or "1 000" in source) and target_unit == "EUR":
        return value * 1000
    return value


def _invert(payload: dict[str, str]) -> dict[str, str]:
    return {value: key for key, value in payload.items()}
