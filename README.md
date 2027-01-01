# Weather Cloud API — POC Cloud Computing (ESEO M1)

Service HTTP conteneurisé et observable permettant de consulter et d'agréger des relevés météo pour 5 villes françaises (mode démo synthétique, sans compte ni jeton).

- **Dépôt GitHub** : https://github.com/WiemBenMsahel/weather-cloud-api
- **Stack** : FastAPI (`python:3.12-slim`), Prometheus (`prom/prometheus:v2.55.1`), Grafana (`grafana/grafana:11.4.0`), Docker Compose.

---

## 1. Service et architecture

### Besoin utilisateur
Un analyste ou une application cliente souhaite :
1. Filtrer les relevés météo par ville, condition et limite (`/weather`).
2. Obtenir des indicateurs agrégés (température min/moy/max, humidité, précipitations, vent, répartition des conditions) globalement ou par ville (`/stats`).
3. Superviser le trafic, les erreurs HTTP et la latence p95 en temps réel.

### Schéma de la stack

```mermaid
flowchart LR
    Client["Client / Script de trafic"] -->|"http://localhost:8080"| API["API FastAPI<br/>(api:8000)"]
    Prom["Prometheus<br/>(prometheus:9090)"] -->|"GET /metrics (5s)"| API
    Grafana["Grafana<br/>(grafana:3000)"] -->|"PromQL<br/>http://prometheus:9090"| Prom
```

### Composants et ports

| Service | Image / Build | Port hôte (`127.0.0.1`) | Port interne | Rôle |
|---|---|---|---|---|
| `api` | `Dockerfile` (`python:3.12-slim`) | `8080` | `8000` | API métier (`/weather`, `/stats`), `/health`, `/metrics` |
| `prometheus` | `prom/prometheus:v2.55.1` | `9090` | `9090` | Collecte et stockage des métriques (`scrape_interval: 5s`) |
| `grafana` | `grafana/grafana:11.4.0` | `3000` | `3000` | Visualisation auto-provisionnée (3 panneaux) |

Les communications inter-conteneurs passent exclusivement par le réseau Docker Compose `monitoring_net` via les noms de services (`api:8000`, `prometheus:9090`).

---

## 2. Préparation

### Prérequis
- **Docker** et **Docker Compose** (v2+)
- **Python 3** (optionnel, uniquement pour exécuter le script de trafic `scripts/traffic_demo.py` sans aucune dépendance externe)

### Données, source et licence
- Le mode démo utilise [`data/weather_demo.csv`](data/weather_demo.csv), un **échantillon synthétique de 50 lignes** (5 villes × 10 jours).
- Il fonctionne **immédiatement sans compte ni jeton API**.
- Détails du schéma, sources de référence (Météo-France / Open-Meteo) et licences documentés dans [`data/README.md`](data/README.md).

### Variables d'environnement
Aucun secret n'est requis. Les paramètres par défaut (ports et identifiants locaux Grafana) sont documentés dans [`.env.example`](.env.example).

---

## 3. Démarrage et validation

### Lancer la stack depuis un clone propre

```bash
git clone https://github.com/WiemBenMsahel/weather-cloud-api.git
cd weather-cloud-api

docker compose config
docker compose up --build -d
docker compose ps
```

### URLs locales
- **API** : http://localhost:8080
- **Documentation interactive (Swagger)** : http://localhost:8080/docs
- **Healthcheck** : http://localhost:8080/health
- **Métriques brutes** : http://localhost:8080/metrics
- **Prometheus (Targets)** : http://localhost:9090/targets
- **Grafana** : http://localhost:3000 (identifiants : `admin` / `admin`)

### Exemples d'appels et réponses attendues
*(Sous PowerShell Windows, utiliser `curl.exe` au lieu de `curl`.)*

```bash
# Santé (HTTP 200)
curl http://localhost:8080/health
# -> {"status":"ok","records_loaded":50}

# Route métier 1 : relevés filtrés (HTTP 200)
curl "http://localhost:8080/weather?city=Angers&limit=2"
# -> {"count":2,"total":10,"filters":{"city":"Angers","condition":null,"limit":2},"data":[...]}

# Route métier 2 : agrégats météo (HTTP 200)
curl "http://localhost:8080/stats?city=Angers"
# -> {"scope":"Angers","records":10,"temp_min_c":4.9,"temp_avg_c":6.68,"temp_max_c":8.9,"humidity_avg_pct":76.9,"precipitation_total_mm":12.6,"wind_avg_kmh":15.0,"conditions":{"rain":3,"cloudy":3,"partly_cloudy":2,"sunny":2}}

# Cas d'erreur : ville inconnue (HTTP 404)
curl -i "http://localhost:8080/weather?city=Atlantis"
# -> {"detail":"Ville 'Atlantis' introuvable. Villes disponibles : Angers, Bordeaux, Lyon, Marseille, Paris."}

# Cas d'erreur : paramètre invalide (HTTP 422)
curl -i "http://localhost:8080/weather?limit=0"
```

---

## 4. Monitoring (Prometheus & Grafana)

### Métriques exposées
- `http_requests_total{method, endpoint, status}` (compteur)
- `http_request_duration_seconds{method, endpoint}` (histogramme en secondes)
- Les routes techniques `/metrics`, `/health`, `/docs`, `/redoc`, `/openapi.json` et `/favicon.ico` sont **exclues** des métriques métier.
- Les labels utilisent le modèle de route (`/weather`, `/stats` ou `unmatched`), sans paramètres de requête ni identifiants.

### Rejouer le scénario de test et de trafic

```bash
# Test fumée rapide uniquement (200 / 404 / 422)
python scripts/traffic_demo.py --smoke-only

# Scénario complet (~75 s à ~2,5 req/s, ~25 % d'erreurs 4xx)
python scripts/traffic_demo.py
```

### Vérifier la collecte et lire le dashboard
1. Ouvrir **Prometheus Targets** : http://localhost:9090/targets → vérifier que `api` est **`UP` (1/1)** (ou requêter `up{job="api"}` → `1`).
2. Ouvrir **Grafana** : http://localhost:3000 (`admin` / `admin`) → **Dashboards** → **Weather Cloud API — Monitoring**.
   - La source Prometheus et le dashboard sont **auto-provisionnés** via `monitoring/grafana/provisioning/`.
   - Le JSON reste également réimportable manuellement depuis [`monitoring/grafana/dashboards/weather-api-dashboard.json`](monitoring/grafana/dashboards/weather-api-dashboard.json).
3. Les 3 panneaux :
   - **Trafic (`req/s`)** : `sum(rate(http_requests_total{job="api"}[1m]))`
   - **Erreurs HTTP (`req/s`, 4xx/5xx)** : `sum(rate(http_requests_total{job="api",status=~"[45].."}[1m]))`
   - **Latence p95 (`s`)** : `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="api"}[1m])))`

Les captures et l'interprétation détaillée des signaux sont disponibles dans [`docs/evidence.md`](docs/evidence.md). Le rapport complet du projet se trouve en Markdown dans [`docs/rapport.md`](docs/rapport.md) et en PDF dans [`docs/rapport.pdf`](docs/rapport.pdf).

---

## 5. Arrêt et accès

### Arrêter la stack

```bash
docker compose down
```

### Arborescence du dépôt

```text
weather-cloud-api/
├── README.md
├── Dockerfile
├── compose.yaml
├── .dockerignore
├── .gitignore
├── .env.example
├── app/
│   ├── __init__.py
│   ├── main.py
│   └── requirements.txt
├── data/
│   ├── README.md
│   └── weather_demo.csv
├── monitoring/
│   ├── prometheus.yml
│   └── grafana/
│       ├── dashboards/weather-api-dashboard.json
│       └── provisioning/
│           ├── dashboards/dashboards.yml
│           └── datasources/prometheus.yml
├── scripts/
│   └── traffic_demo.py
└── docs/
    ├── evidence.md
    ├── rapport.md
    ├── rapport.pdf
    ├── prometheus-targets.png
    └── grafana-dashboard.jpg
```

### Version remise
- Dépôt public : https://github.com/WiemBenMsahel/weather-cloud-api
- Tag recommandé : `v1.1`
