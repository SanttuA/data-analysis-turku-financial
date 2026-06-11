from __future__ import annotations

import argparse
from typing import Sequence

from turku_finance.datasets import build_processed_datasets
from turku_finance.forecasting import run_backtests, run_forecasts
from turku_finance.reporting import build_report
from turku_finance.sources import discover_sources, fetch_source_payloads


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="turku-finance")
    subparsers = parser.add_subparsers(dest="command", required=True)

    source_parser = subparsers.add_parser("source", help="Source discovery utilities")
    source_subparsers = source_parser.add_subparsers(dest="source_command", required=True)
    source_subparsers.add_parser("discover", help="Discover official source surfaces")

    ingest_parser = subparsers.add_parser("ingest", help="Fetch raw official source payloads")
    ingest_parser.add_argument("--source", default="all")
    ingest_parser.add_argument("--municipality", default="853")

    build_parser_ = subparsers.add_parser("build-datasets", help="Build processed datasets")
    build_parser_.add_argument("--municipality", default="853")

    backtest_parser = subparsers.add_parser("backtest", help="Run model backtests")
    backtest_parser.add_argument("--track", default="all")

    forecast_parser = subparsers.add_parser("forecast", help="Run forecasts")
    forecast_parser.add_argument("--horizon", type=int, default=5)
    forecast_parser.add_argument("--scenario", action="append", default=[])

    subparsers.add_parser("report", help="Build reports")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "source" and args.source_command == "discover":
        rows = discover_sources()
        print(f"Discovered {len(rows)} source surfaces.")
        return 0

    if args.command == "ingest":
        rows = fetch_source_payloads(args.source, args.municipality)
        print(f"Fetched {len(rows)} raw source payloads.")
        return 0

    if args.command == "build-datasets":
        summary = build_processed_datasets(args.municipality)
        print(f"Built {len(summary['tables'])} processed tables.")
        return 0

    if args.command == "backtest":
        rows = run_backtests(args.track)
        print(f"Wrote {len(rows)} backtest rows.")
        return 0

    if args.command == "forecast":
        scenarios = args.scenario or ["baseline"]
        rows = run_forecasts(args.horizon, scenarios)
        print(f"Wrote {len(rows)} forecast rows.")
        return 0

    if args.command == "report":
        report = build_report()
        print(f"Built report at {report['generated_at']}.")
        return 0

    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
