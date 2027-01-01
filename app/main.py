"""API météo de démonstration (POC ESEO Cloud Computing)."""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter as PromCounter, Histogram, generate_latest

from app.live_weather import CITY_COORDS, fetch_open_meteo_city
from app.storage import WeatherStore

# Journalisation structurée JSON sur stdout (compatible Docker / Cloud Logging / Loki)
logger = logging.getLogger("weather_cloud_api")
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


def log_json(event: str, level: str = "INFO", **fields: Any) -> None:
    """Écrit un log JSON structuré sur une seule ligne."""
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": level,
        "service": "weather-cloud-api",
        "event": event,
        **fields,
    }
    logger.log(getattr(logging, level.upper(), logging.INFO), json.dumps(payload, ensure_ascii=False))

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "weather_demo.csv"
DATA_PATH = Path(os.getenv("DATA_PATH", str(DEFAULT_DATA_PATH)))
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", str(DATA_PATH.with_suffix(".db"))))
DATA_SOURCE = os.getenv("DATA_SOURCE", "demo").strip().lower()

# Routes techniques exclues des métriques métier (les scrapes /metrics ne polluent pas le trafic)
EXCLUDED_METRICS_PATHS = {"/metrics", "/health", "/docs", "/redoc", "/openapi.json", "/favicon.ico"}

# Métriques Prometheus (sans labels à haute cardinalité : ni IP, ni URL brute, ni paramètres)
HTTP_REQUESTS_TOTAL = PromCounter(
    "http_requests_total",
    "Nombre total de requêtes HTTP sur les routes métier",
    ["method", "endpoint", "status"],
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "Durée des requêtes HTTP métier en secondes",
    ["method", "endpoint"],
    buckets=(0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

STORE: WeatherStore | None = None
AVAILABLE_CITIES: list[str] = []


def get_store() -> WeatherStore:
    """Retourne le store SQLite initialisé."""
    global STORE, AVAILABLE_CITIES
    if STORE is None:
        STORE = WeatherStore(SQLITE_PATH, csv_fallback_path=DATA_PATH)
        AVAILABLE_CITIES = STORE.available_cities()
    return STORE


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global STORE, AVAILABLE_CITIES
    STORE = WeatherStore(SQLITE_PATH, csv_fallback_path=DATA_PATH)
    AVAILABLE_CITIES = STORE.available_cities()
    log_json(
        "startup",
        storage="sqlite",
        db_path=str(SQLITE_PATH),
        records_loaded=STORE.count(),
        cities=AVAILABLE_CITIES,
    )
    yield


app = FastAPI(
    title="Weather Cloud API",
    description="API POC de relevés météo synthétiques (mode démo sans jeton).",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def prometheus_metrics_middleware(request: Request, call_next):
    """Instrumente les routes métier pour Prometheus (exclut /metrics et /health)."""
    path = request.url.path
    if path in EXCLUDED_METRICS_PATHS:
        return await call_next(request)

    start_time = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.perf_counter() - start_time
        route = request.scope.get("route")
        endpoint = route.path if route is not None else "unmatched"
        method = request.method
        HTTP_REQUESTS_TOTAL.labels(
            method=method,
            endpoint=endpoint,
            status=str(status_code),
        ).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(
            method=method,
            endpoint=endpoint,
        ).observe(duration)
        log_json(
            "http_request",
            level="WARNING" if status_code >= 400 and status_code < 500 else ("ERROR" if status_code >= 500 else "INFO"),
            method=method,
            endpoint=endpoint,
            status=status_code,
            duration_ms=round(duration * 1000, 3),
        )


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Expose les métriques au format Prometheus."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/")
def root() -> dict[str, Any]:
    """Résumé des routes disponibles."""
    return {
        "service": "weather-cloud-api",
        "mode": DATA_SOURCE,
        "storage": "sqlite",
        "cities": get_store().available_cities(),
        "endpoints": [
            "/health",
            "/metrics",
            "/cities",
            "/weather?city=Angers&limit=10",
            "/stats?city=Angers",
            "/compare?city1=Angers&city2=Marseille",
            "/live?city=Angers",
        ],
    }


@app.get("/health")
def health() -> dict[str, Any]:
    """Contrôle de santé du service."""
    return {
        "status": "ok",
        "data_source": DATA_SOURCE,
        "storage": "sqlite",
        "records_loaded": get_store().count(),
    }


@app.get("/weather")
def get_weather(
    city: str | None = Query(default=None, description="Filtrer par nom de ville (ex: Angers)."),
    condition: str | None = Query(
        default=None,
        description="Filtrer par condition (sunny, partly_cloudy, cloudy, rain).",
    ),
    limit: int = Query(default=10, ge=1, le=100, description="Nombre maximal de résultats."),
) -> dict[str, Any]:
    """Retourne les relevés météo filtrés depuis SQLite."""
    store = get_store()
    if city is not None:
        city_check, total_city = store.query_weather(city=city, limit=1)
        if total_city == 0 or not city_check:
            raise HTTPException(
                status_code=404,
                detail=f"Ville '{city}' introuvable. Villes disponibles : {', '.join(store.available_cities())}.",
            )

    rows, total = store.query_weather(city=city, condition=condition, limit=limit)
    if condition is not None and total == 0:
        raise HTTPException(
            status_code=404,
            detail=f"Aucun relevé trouvé pour la condition '{condition}'.",
        )

    return {
        "count": len(rows),
        "total": total,
        "filters": {
            "city": city,
            "condition": condition,
            "limit": limit,
        },
        "data": rows,
    }


def _compute_stats(subset: list[dict[str, Any]], scope: str) -> dict[str, Any]:
    """Calcule les indicateurs agrégés sur un sous-ensemble non vide de relevés."""
    n = len(subset)
    temps = [r["temp_c"] for r in subset]
    humidities = [r["humidity_pct"] for r in subset]
    precipitations = [r["precipitation_mm"] for r in subset]
    winds = [r["wind_kmh"] for r in subset]
    conditions = dict(Counter(r["condition"] for r in subset))
    return {
        "scope": scope,
        "records": n,
        "temp_min_c": round(min(temps), 2),
        "temp_avg_c": round(sum(temps) / n, 2),
        "temp_max_c": round(max(temps), 2),
        "humidity_avg_pct": round(sum(humidities) / n, 1),
        "precipitation_total_mm": round(sum(precipitations), 2),
        "wind_avg_kmh": round(sum(winds) / n, 1),
        "conditions": conditions,
    }


@app.get("/cities")
def get_cities() -> dict[str, Any]:
    """Retourne les villes disponibles avec un résumé synthétique (requête SQL GROUP BY)."""
    items = get_store().cities_summary()
    return {"count": len(items), "cities": items}


@app.get("/stats")
def get_stats(
    city: str | None = Query(default=None, description="Calculer les statistiques pour une ville."),
) -> dict[str, Any]:
    """Calcule des agrégats météo (global ou par ville)."""
    store = get_store()
    subset = store.get_records(city=city)
    if city is not None and not subset:
        raise HTTPException(
            status_code=404,
            detail=f"Ville '{city}' introuvable. Villes disponibles : {', '.join(store.available_cities())}.",
        )

    return _compute_stats(subset, subset[0]["city"] if city is not None else "all")


@app.get("/live")
def get_live_weather(
    city: str = Query(..., description="Nom de la ville (ex: Angers, Paris, Lyon, Marseille, Bordeaux)."),
) -> dict[str, Any]:
    """Interroge Open-Meteo (sans clé) avec repli automatique sur la base SQLite de démo."""
    canonical = next((c for c in CITY_COORDS if c.lower() == city.strip().lower()), None)
    if canonical is None:
        raise HTTPException(
            status_code=404,
            detail=f"Ville '{city}' introuvable. Villes disponibles : {', '.join(sorted(CITY_COORDS))}.",
        )

    fallback_reason: str | None = None
    if DATA_SOURCE == "live":
        try:
            rows = fetch_open_meteo_city(canonical)
            return {
                "city": canonical,
                "source": "open-meteo",
                "fallback": False,
                "count": len(rows),
                "data": rows,
            }
        except RuntimeError as exc:
            fallback_reason = str(exc)
            log_json("open_meteo_fallback", level="WARNING", city=canonical, reason=fallback_reason)
    else:
        fallback_reason = "DATA_SOURCE=demo (mode hors-ligne actif par défaut)"

    rows = get_store().get_records(city=canonical)
    return {
        "city": canonical,
        "source": "demo-sqlite",
        "fallback": DATA_SOURCE == "live",
        "reason": fallback_reason,
        "count": len(rows),
        "data": rows,
    }


@app.get("/compare")
def compare_cities(
    city1: str = Query(..., description="Première ville à comparer (ex: Angers)."),
    city2: str = Query(..., description="Seconde ville à comparer (ex: Marseille)."),
) -> dict[str, Any]:
    """Compare les indicateurs météo moyens entre deux villes."""
    store = get_store()
    if city1.strip().lower() == city2.strip().lower():
        raise HTTPException(
            status_code=400,
            detail="Veuillez indiquer deux villes différentes pour la comparaison.",
        )

    sub1 = store.get_records(city=city1)
    if not sub1:
        raise HTTPException(
            status_code=404,
            detail=f"Ville '{city1}' introuvable. Villes disponibles : {', '.join(store.available_cities())}.",
        )

    sub2 = store.get_records(city=city2)
    if not sub2:
        raise HTTPException(
            status_code=404,
            detail=f"Ville '{city2}' introuvable. Villes disponibles : {', '.join(store.available_cities())}.",
        )

    s1 = _compute_stats(sub1, sub1[0]["city"])
    s2 = _compute_stats(sub2, sub2[0]["city"])

    return {
        "city1": s1,
        "city2": s2,
        "delta_city1_minus_city2": {
            "temp_avg_diff_c": round(s1["temp_avg_c"] - s2["temp_avg_c"], 2),
            "humidity_avg_diff_pct": round(s1["humidity_avg_pct"] - s2["humidity_avg_pct"], 1),
            "precipitation_total_diff_mm": round(
                s1["precipitation_total_mm"] - s2["precipitation_total_mm"], 2
            ),
            "wind_avg_diff_kmh": round(s1["wind_avg_kmh"] - s2["wind_avg_kmh"], 1),
        },
    }
