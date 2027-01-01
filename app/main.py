"""API météo de démonstration (POC ESEO M1 Cloud Computing)."""

from __future__ import annotations

import csv
import os
import time
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter as PromCounter, Histogram, generate_latest

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "weather_demo.csv"
DATA_PATH = Path(os.getenv("DATA_PATH", str(DEFAULT_DATA_PATH)))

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

RECORDS: list[dict[str, Any]] = []
AVAILABLE_CITIES: list[str] = []


def load_weather_data(path: Path) -> list[dict[str, Any]]:
    """Charge et normalise les relevés météo depuis un fichier CSV."""
    if not path.exists():
        raise FileNotFoundError(f"Fichier de données introuvable : {path}")

    rows: list[dict[str, Any]] = []
    with path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(
                {
                    "date": row["date"].strip(),
                    "city": row["city"].strip(),
                    "temp_c": float(row["temp_c"]),
                    "humidity_pct": int(row["humidity_pct"]),
                    "precipitation_mm": float(row["precipitation_mm"]),
                    "wind_kmh": float(row["wind_kmh"]),
                    "condition": row["condition"].strip(),
                }
            )
    return rows


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global RECORDS, AVAILABLE_CITIES
    RECORDS = load_weather_data(DATA_PATH)
    AVAILABLE_CITIES = sorted({r["city"] for r in RECORDS})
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


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    """Expose les métriques au format Prometheus."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/")
def root() -> dict[str, Any]:
    """Résumé des routes disponibles."""
    return {
        "service": "weather-cloud-api",
        "mode": "demo (synthetic data)",
        "cities": AVAILABLE_CITIES,
        "endpoints": [
            "/health",
            "/metrics",
            "/weather?city=Angers&limit=10",
            "/stats?city=Angers",
        ],
    }


@app.get("/health")
def health() -> dict[str, Any]:
    """Contrôle de santé du service."""
    return {
        "status": "ok",
        "records_loaded": len(RECORDS),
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
    """Retourne les relevés météo filtrés."""
    filtered = RECORDS

    if city is not None:
        city_key = city.strip().lower()
        filtered = [r for r in filtered if r["city"].lower() == city_key]
        if not filtered:
            raise HTTPException(
                status_code=404,
                detail=f"Ville '{city}' introuvable. Villes disponibles : {', '.join(AVAILABLE_CITIES)}.",
            )

    if condition is not None:
        cond_key = condition.strip().lower()
        filtered = [r for r in filtered if r["condition"].lower() == cond_key]
        if not filtered:
            raise HTTPException(
                status_code=404,
                detail=f"Aucun relevé trouvé pour la condition '{condition}'.",
            )

    return {
        "count": len(filtered[:limit]),
        "total": len(filtered),
        "filters": {
            "city": city,
            "condition": condition,
            "limit": limit,
        },
        "data": filtered[:limit],
    }


@app.get("/stats")
def get_stats(
    city: str | None = Query(default=None, description="Calculer les statistiques pour une ville."),
) -> dict[str, Any]:
    """Calcule des agrégats météo (global ou par ville)."""
    subset = RECORDS

    if city is not None:
        city_key = city.strip().lower()
        subset = [r for r in RECORDS if r["city"].lower() == city_key]
        if not subset:
            raise HTTPException(
                status_code=404,
                detail=f"Ville '{city}' introuvable. Villes disponibles : {', '.join(AVAILABLE_CITIES)}.",
            )

    n = len(subset)
    temps = [r["temp_c"] for r in subset]
    humidities = [r["humidity_pct"] for r in subset]
    precipitations = [r["precipitation_mm"] for r in subset]
    winds = [r["wind_kmh"] for r in subset]
    conditions = dict(Counter(r["condition"] for r in subset))

    return {
        "scope": subset[0]["city"] if city is not None else "all",
        "records": n,
        "temp_min_c": round(min(temps), 2),
        "temp_avg_c": round(sum(temps) / n, 2),
        "temp_max_c": round(max(temps), 2),
        "humidity_avg_pct": round(sum(humidities) / n, 1),
        "precipitation_total_mm": round(sum(precipitations), 2),
        "wind_avg_kmh": round(sum(winds) / n, 1),
        "conditions": conditions,
    }
