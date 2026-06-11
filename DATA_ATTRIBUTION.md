# Data Licence And Attribution

This repository's code is licensed separately from the official data it downloads. See `LICENSE` for the project code licence.

Raw files in `data/raw/`, processed files in `data/processed/`, report excerpts, charts, and forecast outputs may contain third-party official data. Those data remain under the original publisher licence or terms. This project does not relicense source data.

## Required Attribution

Use the following attribution when publishing outputs from the default pipeline run:

> Contains public-sector data from Statistics Finland PxWeb, Valtiokonttori / Tutkihallintoa.fi, City of Turku / Avoindata.fi, HILMA, Verohallinto, and Kuntaliitto where available. Data have been processed by the Turku Financial Data Pipeline. Source gaps and failed source fetches are documented in `reports/source_notes.md` and raw metadata sidecars.

For outputs based on the current implemented analysis, the controlling numeric source is:

> Source: Statistics Finland PxWeb, `Kuntien talous ja toiminta` and `Kuntien avainluvut`; retrieved through `https://pxdata.stat.fi/PxWeb/api/v1/fi/`; processed by the Turku Financial Data Pipeline.

## Source Terms

| Source | Used for | Licence / terms recorded for this project | Attribution guidance |
|---|---|---|---|
| Statistics Finland PxWeb | Municipal finance actuals, municipal key figures, demographics | CC BY 4.0 according to Statistics Finland open data guidance | Mention Statistics Finland as source and preserve table names when publishing derived outputs. |
| Valtiokonttori / Tutkihallintoa.fi | Municipal finance source discovery and future API surface | Official public source; API access described by Valtiokonttori / Tutkihallintoa.fi | Mention Valtiokonttori / Tutkihallintoa.fi when data from this source controls a table or claim. |
| Avoindata.fi / City of Turku | City of Turku CKAN discovery; matched Turku datasets are dataset-specific | Dataset-specific. Current matched Turku population forecast payload declares Creative Commons Attribution 4.0. Purchase-invoice search returned no direct City of Turku match. | Use the licence declared by each CKAN dataset. Do not treat all Avoindata results as one blanket licence. |
| HILMA | Public procurement source discovery | Official public procurement notice service; terms not pinned beyond source metadata in this project | Mention HILMA / hankintailmoitukset.fi when notice data are used. |
| City of Turku reports | Budget, annual report, and financial report discovery | Official public source; document-specific terms may apply | Mention City of Turku and the specific report title/year when parsed report data are used. |
| Verohallinto | Tax statistics source discovery | Official public source; statistic/table-specific terms may apply | Mention Verohallinto and the specific statistic/table when parsed tax data are used. |
| Kuntaliitto | Tax revenue forecast framework discovery | Official public source, but the configured URL returned HTTP 404 in the latest run | Keep as a documented source gap until a current official endpoint is verified. |

## Metadata

Every raw download is accompanied by a `.metadata.json` sidecar containing source URL, query parameters or request body, retrieval timestamp, content hash, licence label, authority label, retrieval status, and error details where applicable.

When a downstream output uses a processed row, preserve `source_id`, `source_url`, `provenance_hash`, and `missing_reason` so data provenance remains auditable.

## Not Legal Advice

This file documents source attribution and pipeline behaviour. It is not legal advice. Verify source-specific terms before external publication, especially when adding new parsed sources or redistributing raw official datasets.
