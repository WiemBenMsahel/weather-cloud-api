"""Client léger Open-Meteo (sans clé API) pour le mode données réelles optionnel."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

CITY_COORDS: dict[str, tuple[float, float]] = {
    "Angers": (47.4784, -0.5632),
    "Paris": (48.8566, 2.3522),
    "Lyon": (45.7640, 4.8357),
    "Marseille": (43.2965, 5.3698),
    "Bordeaux": (44.8378, -0.5792),
}

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


def wmo_code_to_condition(code: int | None) -> str:
    """Convertit un code météo WMO en une des 4 conditions de l'API."""
    if code is None:
        return "partly_cloudy"
    if code == 0:
        return "sunny"
    if code in (1, 2):
        return "partly_cloudy"
    if code in (3, 45, 48):
        return "cloudy"
    return "rain"


def fetch_open_meteo_city(city: str, timeout: float = 5.0) -> list[dict[str, Any]]:
    """Récupère les 10 derniers jours météo réels pour une ville via Open-Meteo."""
    canonical = next((c for c in CITY_COORDS if c.lower() == city.strip().lower()), None)
    if canonical is None:
        raise KeyError(city)

    lat, lon = CITY_COORDS[canonical]
    params = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "daily": (
                "temperature_2m_mean,relative_humidity_2m_mean,"
                "precipitation_sum,wind_speed_10m_max,weather_code"
            ),
            "past_days": 9,
            "forecast_days": 1,
            "timezone": "Europe/Paris",
        }
    )
    url = f"{OPEN_METEO_URL}?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "weather-cloud-api/2.0"})

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Open-Meteo indisponible : {exc}") from exc

    daily = payload.get("daily", {})
    dates = daily.get("time", [])
    temps = daily.get("temperature_2m_mean", [])
    humidities = daily.get("relative_humidity_2m_mean", [])
    precips = daily.get("precipitation_sum", [])
    winds = daily.get("wind_speed_10m_max", [])
    codes = daily.get("weather_code", [])

    rows: list[dict[str, Any]] = []
    for i, day in enumerate(dates):
        temp = temps[i] if i < len(temps) and temps[i] is not None else 0.0
        hum = humidities[i] if i < len(humidities) and humidities[i] is not None else 0
        precip = precips[i] if i < len(precips) and precips[i] is not None else 0.0
        wind = winds[i] if i < len(winds) and winds[i] is not None else 0.0
        code = codes[i] if i < len(codes) else None
        rows.append(
            {
                "date": str(day),
                "city": canonical,
                "temp_c": round(float(temp), 1),
                "humidity_pct": int(round(float(hum))),
                "precipitation_mm": round(float(precip), 1),
                "wind_kmh": round(float(wind), 1),
                "condition": wmo_code_to_condition(int(code) if code is not None else None),
            }
        )
    return rows
