# Turku Financial Data Pipeline

Reproducible Python 3.14 workflow for City of Turku municipal finance source discovery, ingestion, dataset construction, forecasting, backtesting, and reporting.

The project is intentionally conservative: raw source files are immutable, every generated row must carry provenance or an explicit missing-data reason, and unofficial or adjacent datasets are not substituted for missing official City of Turku data.

## Quick Start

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

Network-backed source reads are performed only by the source discovery and ingest commands. Tests use mocked/local data by default; live checks are gated behind `RUN_NETWORK_TESTS=1`. Chronos 2 checks are gated behind `RUN_CHRONOS_TESTS=1`.

## Outputs

- `data/raw/`: untouched downloaded payloads with JSON metadata sidecars.
- `data/processed/`: curated Parquet tables and `data_dictionary.csv`.
- `outputs/`: forecasts, backtests, source discovery summaries, and charts.
- `reports/`: English executive report and model/source documentation.

## Licence And Data Attribution

Project code is distributed under the MIT License. Official source data are not relicensed by this repository; they remain under publisher-specific terms.

See:

- `LICENSE` for the code licence.
- `NOTICE.md` for the short licence and third-party-data notice.
- `DATA_ATTRIBUTION.md` for source-specific attribution and data terms.

Default numeric analysis currently uses Statistics Finland PxWeb data. Statistics Finland states that its open statistical data use the CC BY 4.0 licence and may be used when the source is mentioned.

## Python

This project targets Python `>=3.14,<3.15` and the local `.python-version` pins `3.14.3`. Use `UV_CACHE_DIR=.uv-cache` because some managed workspaces expose the default uv cache as read-only.
