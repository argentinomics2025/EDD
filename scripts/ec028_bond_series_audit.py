"""EC-028.3: read-only audit of public bond series in datos.gob.ar (Series de Tiempo API).

Goal: find out which official series could back an own "Spread soberano EC"
(Argentine USD sovereign yield minus US Treasury 10Y) and under which license.
No credentials, no database, no writes. Only the official API host, bounded size.
Never labels any result as EMBI or as "riesgo pais".
"""
import json
import re
import sys
from urllib.parse import urlparse

import requests

HOST = "apis.datos.gob.ar"
SEARCH = "https://apis.datos.gob.ar/series/api/search/"
SERIES = "https://apis.datos.gob.ar/series/api/series"
LIMIT = 2_000_000
QUERIES = (
    "rendimiento titulos tesoro estados unidos",
    "bonos soberanos usd cotizacion",
    "bonos soberanos tir rendimiento",
)
KNOWN_IDS = ("179.1_PARY_COTIZION_0_0_15",)
ID_RE = re.compile(r"^[A-Za-z0-9_.\-]{3,80}$")


def get_json(url, params, *, http=requests):
    if urlparse(url).hostname != HOST or urlparse(url).scheme != "https":
        raise ValueError("Unapproved host")
    r = http.get(url, params=params, timeout=25, headers={"User-Agent": "EconomiaCriolla-EC028-audit/1.0"})
    r.raise_for_status()
    if len(r.content) > LIMIT:
        raise ValueError("Oversized response")
    return r.json()


def pick(meta, *names):
    for name in names:
        value = meta.get(name)
        if value not in (None, ""):
            return value
    return None


def summarize(entry):
    """Compact, defensive view of one search result (field names vary by API version)."""
    field = entry.get("field") or {}
    dataset = entry.get("dataset") or {}
    return {
        "id": pick(field, "id"),
        "title": pick(field, "title", "description"),
        "units": pick(field, "units"),
        "start": pick(field, "time_index_start"),
        "end": pick(field, "time_index_end"),
        "frequency": pick(field, "frequency"),
        "dataset": pick(dataset, "title"),
        "publisher": pick(dataset, "publisher"),
        "source": pick(dataset, "source"),
        "license": pick(dataset, "license"),
    }


def search(query, *, http=requests):
    payload = get_json(SEARCH, {"q": query, "limit": 15}, http=http)
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise ValueError("Unexpected search response")
    return [summarize(x) for x in rows if isinstance(x, dict)]


def latest(series_id, *, http=requests):
    if not ID_RE.fullmatch(series_id):
        raise ValueError("Invalid series id")
    payload = get_json(SERIES, {"ids": series_id, "limit": 5, "sort": "desc", "format": "json"}, http=http)
    rows = payload.get("data")
    if not isinstance(rows, list):
        raise ValueError("Unexpected series response")
    return rows[:5]


def run(*, http=requests):
    found = {}
    for q in QUERIES:
        for item in search(q, http=http):
            if item["id"]:
                found.setdefault(item["id"], item)
    for sid in KNOWN_IDS:
        found.setdefault(sid, {"id": sid})
    report = []
    for sid, meta in sorted(found.items()):
        try:
            meta = dict(meta, latest_rows=latest(sid, http=http))
        except Exception as exc:  # keep auditing the rest, never hide the failure
            meta = dict(meta, latest_error=type(exc).__name__)
        report.append(meta)
    return {"mode": "read_only_audit", "series_found": len(report), "series": report,
            "writes_to_supabase": False, "note": "Not EMBI. License must be checked per series."}


if __name__ == "__main__":
    json.dump(run(), sys.stdout, ensure_ascii=False, sort_keys=True, indent=1)
    print()
