from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any

from turku_finance.config import load_sources_config
from turku_finance.http import fetch_url
from turku_finance.paths import RAW_DIR
from turku_finance.provenance import SourceMetadata, sha256_bytes, utc_now_iso, write_json, write_metadata
from turku_finance.pxweb import pxweb_data_jobs


@dataclass(frozen=True)
class SourceDefinition:
    source_id: str
    label: str
    source_type: str
    authority: str
    license: str
    base_url: str
    raw: dict[str, Any]


def load_source_definitions() -> tuple[dict[str, Any], list[SourceDefinition]]:
    config = load_sources_config()
    sources = [
        SourceDefinition(
            source_id=source_id,
            label=payload["label"],
            source_type=payload["source_type"],
            authority=payload.get("authority", "supporting"),
            license=payload.get("license", "unknown"),
            base_url=payload["base_url"],
            raw=payload,
        )
        for source_id, payload in config.get("sources", {}).items()
    ]
    return config.get("defaults", {}), sources


def _text_from_bytes(body: bytes) -> str:
    return body.decode("utf-8", errors="replace")


def _pattern_matches(text: str, patterns: list[str]) -> list[str]:
    lowered = text.lower()
    return [pattern for pattern in patterns if pattern.lower() in lowered]


def _extract_urls(text: str) -> list[str]:
    urls = sorted(set(re.findall(r"https?://[^'\"<>\s)]+", text)))
    return urls[:100]


def discover_sources() -> list[dict[str, Any]]:
    defaults, sources = load_source_definitions()
    timeout = int(defaults.get("timeout_seconds", 30))
    user_agent = str(defaults.get("user_agent", "turku-finance-pipeline/0.1"))
    rows: list[dict[str, Any]] = []

    for source in sources:
        discovery_job = _discovery_job_for_source(source)
        result = fetch_url(
            discovery_job["url"],
            params=discovery_job.get("params"),
            timeout_seconds=timeout,
            user_agent=user_agent,
        )
        body_hash = sha256_bytes(result.body) if result.body else None
        text = _text_from_bytes(result.body) if result.body else ""
        patterns = list(source.raw.get("discovery_patterns", []))
        row = {
            "source_id": source.source_id,
            "label": source.label,
            "source_type": source.source_type,
            "authority": source.authority,
            "license": source.license,
            "attribution": source.raw.get("attribution"),
            "license_url": source.raw.get("license_url"),
            "terms_url": source.raw.get("terms_url"),
            "url": result.url,
            "query_params": discovery_job.get("params", {}),
            "status": result.status,
            "content_type": result.content_type,
            "content_sha256": body_hash,
            "matched_patterns": _pattern_matches(text, patterns),
            "candidate_urls": _extract_urls(text),
            "error": result.error,
            "notes": discovery_job.get("notes"),
            "discovered_at": utc_now_iso(),
        }
        rows.append(row)

    discovery_path = RAW_DIR / "source_discovery" / "source_discovery.json"
    write_json(discovery_path, rows)
    return rows


def fetch_source_payloads(source_filter: str = "all", municipality_code: str = "853") -> list[dict[str, Any]]:
    defaults, sources = load_source_definitions()
    timeout = int(defaults.get("timeout_seconds", 30))
    user_agent = str(defaults.get("user_agent", "turku-finance-pipeline/0.1"))
    selected = [source for source in sources if source_filter == "all" or source.source_id == source_filter]
    results: list[dict[str, Any]] = []

    for source in selected:
        fetch_jobs = _fetch_jobs_for_source(source, municipality_code)
        for job_index, job in enumerate(fetch_jobs):
            json_body = job.get("json_body")
            body = json.dumps(json_body).encode("utf-8") if json_body is not None else None
            result = fetch_url(
                job["url"],
                params=job.get("params"),
                method=job.get("method", "GET"),
                body=body,
                content_type="application/json" if body is not None else None,
                timeout_seconds=timeout,
                user_agent=user_agent,
            )
            suffix = job.get("suffix", "json")
            raw_dir = RAW_DIR / source.source_id
            raw_dir.mkdir(parents=True, exist_ok=True)
            payload_path = raw_dir / f"{job_index:02d}_{job['name']}.{suffix}"
            if result.body:
                payload_path.write_bytes(result.body)
                content_hash = sha256_bytes(result.body)
            else:
                payload_path.write_bytes(b"")
                content_hash = None

            metadata = SourceMetadata(
                source_id=source.source_id,
                source_url=result.url,
                query_params=job.get("params", {}),
                retrieved_at=utc_now_iso(),
                status=result.status,
                content_sha256=content_hash,
                license=source.license,
                authority=source.authority,
                error=result.error,
                notes=job.get("notes"),
                request_body=json_body,
                attribution=source.raw.get("attribution"),
                license_url=source.raw.get("license_url"),
                terms_url=source.raw.get("terms_url"),
            )
            write_metadata(payload_path.with_suffix(payload_path.suffix + ".metadata.json"), metadata)
            results.append(
                {
                    "source_id": source.source_id,
                    "job": job["name"],
                    "path": str(payload_path),
                    "status": result.status,
                    "url": result.url,
                    "content_sha256": content_hash,
                    "error": result.error,
                }
            )

    write_json(RAW_DIR / "ingest_manifest.json", results)
    return results


def _discovery_job_for_source(source: SourceDefinition) -> dict[str, Any]:
    if source.source_type == "ckan":
        return {
            "url": source.base_url.rstrip("/") + "/organization_show",
            "params": {"id": source.raw.get("organization_id", "turku")},
            "notes": "CKAN organization discovery for the current City of Turku publisher record.",
        }
    return {"url": source.base_url}


def _fetch_jobs_for_source(source: SourceDefinition, municipality_code: str) -> list[dict[str, Any]]:
    if source.source_type == "ckan":
        base = source.base_url.rstrip("/") + "/"
        jobs = [
            {
                "name": "organization_show_turku",
                "url": base + "organization_show",
                "params": {"id": source.raw.get("organization_id", "turku")},
                "suffix": "json",
            }
        ]
        for query in source.raw.get("package_queries", []):
            jobs.append(
                {
                    "name": f"package_search_{_safe_name(query)}",
                    "url": base + "package_search",
                    "params": {"fq": "owner_org:turku", "q": query, "rows": 25},
                    "suffix": "json",
                    "notes": f"City of Turku scoped search for {query}.",
                }
            )
        return jobs

    if source.source_type == "pxweb":
        jobs = [{"name": "catalog_root", "url": source.base_url, "suffix": "json"}]
        for path in source.raw.get("catalog_paths", []):
            jobs.append(
                {
                    "name": f"catalog_{_safe_name(path)}",
                    "url": source.base_url.rstrip("/") + "/" + path,
                    "suffix": "json",
                    "notes": f"Catalog discovery for municipality {municipality_code}.",
                }
            )
        jobs.extend(pxweb_data_jobs(source.base_url, municipality_code))
        return jobs

    suffix = "html"
    return [{"name": "landing_page", "url": source.base_url, "suffix": suffix}]


def _safe_name(value: object) -> str:
    text = str(value).lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_") or "query"


def load_ingest_manifest() -> list[dict[str, Any]]:
    manifest = RAW_DIR / "ingest_manifest.json"
    if not manifest.exists():
        return []
    with manifest.open("r", encoding="utf-8") as handle:
        return json.load(handle)
