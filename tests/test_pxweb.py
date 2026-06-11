from __future__ import annotations

from turku_finance.provenance import write_json
from turku_finance.pxweb import parse_statistics_finland_rows


def test_parse_statistics_finland_finance_payload_converts_thousand_euros(tmp_path) -> None:
    payload_path = tmp_path / "finance.json"
    write_json(
        payload_path,
        {
            "source": "Tilastokeskus",
            "label": "Kuntien tilinpäätökset 2020",
            "id": ["ContentsCode", "Alue", "Tilinpäätöserä", "Vuosi"],
            "size": [1, 1, 2, 1],
            "dimension": {
                "ContentsCode": {
                    "category": {
                        "index": {"EliminatedValue": 0},
                        "label": {"EliminatedValue": "Value"},
                        "unit": {"EliminatedValue": {"base": "1000 euroa"}},
                    }
                },
                "Alue": {"category": {"index": {"853": 0}, "label": {"853": "Turku"}}},
                "Tilinpäätöserä": {
                    "category": {
                        "index": {"verotulot": 0, "toimintakulut": 1},
                        "label": {
                            "verotulot": "Verotulot",
                            "toimintakulut": "Toimintakulut yhteensä",
                        },
                    }
                },
                "Vuosi": {"category": {"index": {"2020": 0}, "label": {"2020": "2020"}}},
            },
            "value": [123.0, 456.0],
        },
    )
    manifest = [
        {
            "source_id": "statistics_finland_pxweb",
            "status": "ok",
            "job": "finance_statement_2020",
            "path": str(payload_path),
            "url": "https://pxdata.stat.fi/example",
        }
    ]
    metrics = {
        "tax_revenues": {"label": "Tax revenues", "unit": "EUR"},
        "operating_expenses": {"label": "Operating expenses", "unit": "EUR"},
    }

    rows = parse_statistics_finland_rows(manifest, metrics, "853")

    actuals = rows["municipal_finance_annual"]
    assert [row["metric_code"] for row in actuals] == ["tax_revenues", "operating_expenses"]
    assert actuals[0]["value"] == 123000.0
    assert actuals[1]["value"] == 456000.0
    assert actuals[0]["value_type"] == "actual"
