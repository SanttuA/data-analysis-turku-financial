from __future__ import annotations

from turku_finance.schemas import FACT_COLUMNS, validate_fact_rows


def test_fact_rows_require_provenance_for_values() -> None:
    row = {column: "" for column in FACT_COLUMNS}
    row.update({"value": 12, "missing_reason": ""})
    errors = validate_fact_rows([row])
    assert "value present without provenance_hash" in errors[0]


def test_fact_rows_allow_explicit_missing_reason() -> None:
    row = {column: "" for column in FACT_COLUMNS}
    row.update({"value": None, "missing_reason": "source_not_ingested"})
    assert validate_fact_rows([row]) == []
