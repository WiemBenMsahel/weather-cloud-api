# Preuves de fonctionnement et d'observabilité

## 1. Résultats API — cas valides et cas d'erreur

### `GET /health` → HTTP `200`
```json
{
  "status": "ok",
  "records_loaded": 50
}
```

### `GET /weather?city=Angers&limit=2` → HTTP `200`
```json
{
  "count": 2,
  "total": 10,
  "filters": {
    "city": "Angers",
    "condition": null,
    "limit": 2
  },
  "data": [
    {
      "date": "2026-01-01",
      "city": "Angers",
      "temp_c": 6.2,
      "humidity_pct": 82,
      "precipitation_mm": 2.4,
      "wind_kmh": 18.5,
      "condition": "rain"
    },
    {
      "date": "2026-01-02",
      "city": "Angers",
      "temp_c": 5.8,
      "humidity_pct": 80,
      "precipitation_mm": 1.2,
      "wind_kmh": 15.0,
      "condition": "cloudy"
    }
  ]
}
```

### `GET /stats?city=Angers` → HTTP `200`
```json
{
  "scope": "Angers",
  "records": 10,
  "temp_min_c": 4.9,
  "temp_avg_c": 6.68,
  "temp_max_c": 8.9,
  "humidity_avg_pct": 76.9,
  "precipitation_total_mm": 12.6,
  "wind_avg_kmh": 15.0,
  "conditions": {
    "rain": 3,
    "cloudy": 3,
    "partly_cloudy": 2,
    "sunny": 2
  }
}
```

### `GET /weather?city=Atlantis` → HTTP `404` (ville introuvable)
```json
{
  "detail": "Ville 'Atlantis' introuvable. Villes disponibles : Angers, Bordeaux, Lyon, Marseille, Paris."
}
```

### `GET /weather?limit=0` → HTTP `422` (validation des paramètres)
Rejeté automatiquement par FastAPI (`limit` doit être compris entre `1` et `100`).

---

## 2. Collecte Prometheus (`api` = `UP`)

Capture de l'interface **Prometheus Targets** (`http://localhost:9090/targets`) confirmant que la cible `http://api:8000/metrics` (`job="api"`) est collectée avec succès :

![Prometheus target api UP](./prometheus-targets.png)

- **Endpoint collecté** : `http://api:8000/metrics` (réseau interne Docker Compose)
- **État** : `UP` (`1/1`)
- **Durée du scrape** : `1,7 ms`
- **Exclusion** : les appels vers `/metrics` et `/health` sont exclus de `http_requests_total` et `http_request_duration_seconds`.

---

## 3. Dashboard Grafana (3 panneaux après trafic)

Capture du dashboard auto-provisionné **Weather Cloud API — Monitoring** (`http://localhost:3000`) pendant et après l'exécution du scénario `scripts/traffic_demo.py` :

![Grafana dashboard 3 panels](./grafana-dashboard.jpg)

---

## 4. Interprétation des signaux observés

1. **Trafic (`req/s`)** : le débit monte nettement autour de **20:15** jusqu'à un pic d'environ **0,46 req/s**, puis redescend à **0 req/s** dès l'arrêt du scénario de test. Cela confirme que le compteur `http_requests_total{job="api"}` réagit uniquement aux appels métier (les scrapes Prometheus toutes les 5 s n'apparaissent pas).
2. **Erreurs HTTP (`4xx/5xx`, `req/s`)** : un pic d'erreurs apparaît sur la même fenêtre temporelle (jusqu'à **~0,18 req/s**), directement provoqué par les requêtes volontairement invalides du script (`404` sur ville inconnue et `422` sur `limit=0`/`999`).
3. **Latence p95 (secondes)** : la latence démarre autour de **~21 ms** sur les premières requêtes (mise en chauffe initiale du processus / connexions), puis descend rapidement et se stabilise aux alentours de **1 à 2 ms** car le jeu de données CSV est chargé en mémoire au démarrage de l'API.

Ces observations confirment le bon fonctionnement de bout en bout : API → `/metrics` → Prometheus → Grafana.
