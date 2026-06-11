from __future__ import annotations

from turku_finance.sources import load_source_definitions


def test_sources_config_contains_official_surfaces() -> None:
    _, sources = load_source_definitions()
    source_ids = {source.source_id for source in sources}
    assert "statistics_finland_pxweb" in source_ids
    assert "avoindata_ckan" in source_ids
    assert "tutkihallintoa_municipal_finance" in source_ids
