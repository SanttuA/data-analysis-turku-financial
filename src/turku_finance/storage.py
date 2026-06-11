from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Iterable

import pyarrow as pa
import pyarrow.parquet as pq


def normalize_rows(rows: Iterable[dict[str, Any]], columns: list[str] | None = None) -> list[dict[str, Any]]:
    materialized = list(rows)
    if columns is None:
        seen: list[str] = []
        for row in materialized:
            for key in row:
                if key not in seen:
                    seen.append(key)
        columns = seen
    return [{column: row.get(column) for column in columns} for row in materialized]


def write_csv(path: Path, rows: Iterable[dict[str, Any]], columns: list[str] | None = None) -> None:
    materialized = normalize_rows(rows, columns)
    if columns is None:
        columns = list(materialized[0].keys()) if materialized else []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(materialized)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_parquet(path: Path, rows: Iterable[dict[str, Any]], columns: list[str] | None = None) -> None:
    materialized = normalize_rows(rows, columns)
    if columns is None:
        columns = list(materialized[0].keys()) if materialized else []
    arrays = {column: [row.get(column) for row in materialized] for column in columns}
    table = pa.table(arrays)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)


def read_parquet(path: Path) -> list[dict[str, Any]]:
    table = pq.read_table(path)
    return table.to_pylist()
