from __future__ import annotations

import json

from turku_finance.provenance import SourceMetadata, sha256_bytes, write_metadata


def test_sha256_bytes_is_stable() -> None:
    assert sha256_bytes(b"turku") == "a84998577c6fd0a78aacfea6154a14ea9ce98d8d1e59d050e05849f4062bd319"


def test_write_metadata_round_trips(tmp_path) -> None:
    metadata = SourceMetadata(
        source_id="source",
        source_url="https://example.test",
        query_params={"q": "turku"},
        retrieved_at="2026-06-11T00:00:00+00:00",
        status="ok",
        content_sha256="abc",
        license="official",
        authority="primary",
    )
    path = tmp_path / "payload.metadata.json"
    write_metadata(path, metadata)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["source_id"] == "source"
    assert loaded["query_params"] == {"q": "turku"}
