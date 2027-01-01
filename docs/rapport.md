# Rapport de projet — Weather Cloud API

| Champ | Détail |
|---|---|
| **Intitulé** | Projet final de cloud computing — *Du service local à une application conteneurisée et observable* |
| **Formation** | ESEO M1 — Année 2026-2027 |
| **Auteure** | Wiem Ben Msahel |
| **Dépôt GitHub** | https://github.com/WiemBenMsahel/weather-cloud-api |
| **Version remise** | Tag `v1.2` (inclut l'ensemble du projet, ce rapport Markdown et le PDF) |
| **Date** | 1er janvier 2027 |

---

## 1. Contexte et objectifs

L'objectif de ce projet est de concevoir et livrer un **POC (Proof of Concept)** répondant à un besoin métier simple à partir d'un jeu de données, puis de le rendre **reproductible, conteneurisé et observable** depuis un seul dépôt GitHub.

Les quatre piliers attendus sont :
1. Une **API métier** exposant au moins deux routes utiles, un contrôle de santé (`/health`) et une exposition de métriques (`/metrics`).
2. Une **stack Docker Compose** complète réunissant l'API, Prometheus et Grafana, démarrable sans installer de runtime applicatif sur la machine hôte.
3. Un **monitoring fonctionnel** mesurant le trafic, les erreurs HTTP et la latence p95, démontré à l'aide d'un scénario de trafic mixte (valide et invalide).
4. Un **dépôt GitHub propre et documenté** permettant à un tiers de cloner, démarrer, tester, observer et arrêter le service.

Le déploiement reste volontairement **local** afin de reproduire fidèlement les pratiques cloud (conteneurisation, réseaux internes, configuration par variables d'environnement, observabilité) sans nécessiter de compte cloud payant.

---

## 2. Choix du sujet et préparation des données

### 2.1 Sujet retenu : consultation et agrégation de relevés météo
Le sujet **Météo (`weather-cloud-api`)** a été retenu car il est immédiatement compréhensible, pertinent pour démontrer à la fois du **filtrage** et de l'**agrégation**, et simple à tester avec des cas nominaux et des cas d'erreur clairs (ville ou condition inconnue, paramètre `limit` hors bornes).

### 2.2 Mode démo sans compte ni jeton
Le fichier [`data/weather_demo.csv`](../data/weather_demo.csv) contient **50 relevés journaliers synthétiques** (5 villes françaises : Angers, Paris, Lyon, Marseille, Bordeaux × 10 jours). Il ne contient aucune donnée personnelle et permet de démarrer immédiatement l'API sans clé API ni accès réseau externe.

| Colonne | Type | Unité / Valeurs |
|---|---|---|
| `date` | date (ISO 8601) | `YYYY-MM-DD` |
| `city` | string | Nom de la ville |
| `temp_c` | float | Température moyenne (°C) |
| `humidity_pct` | integer | Humidité relative (%) |
| `precipitation_mm` | float | Précipitations journalières (mm) |
| `wind_kmh` | float | Vent moyen (km/h) |
| `condition` | string | `sunny`, `partly_cloudy`, `cloudy`, `rain` |

### 2.3 Source de référence et licences
Conformément aux exigences du sujet, le caractère synthétique de l'échantillon est explicitement indiqué dans [`data/README.md`](../data/README.md), et deux sources réelles ouvertes sont documentées séparément pour une utilisation complète :
- **Météo-France (Open Data)** — https://meteo.data.gouv.fr/ (Licence Ouverte 2.0 / Etalab).
- **Open-Meteo** — https://open-meteo.com/ (CC BY 4.0, attribution requise, sans clé API pour usage non commercial).

---

## 3. Conception de l'API métier

L'API est développée avec **Python 3.12** et **FastAPI** (`fastapi==0.115.6`, `uvicorn[standard]==0.34.0`, `prometheus-client==0.21.1`). Le jeu de données CSV est chargé une seule fois en mémoire au démarrage via le mécanisme `lifespan` de FastAPI, à partir du chemin configurable par la variable d'environnement `DATA_PATH`.

### 3.1 Routes exposées

| Route | Type | Paramètres | Réponses attendues |
|---|---|---|---|
| `GET /` | Information | — | `200` : résumé du service, villes et routes |
| `GET /health` | Technique | — | `200` : `{"status": "ok", "records_loaded": 50}` |
| `GET /metrics` | Technique | — | `200` : métriques au format texte Prometheus |
| `GET /weather` | **Métier** | `city`, `condition`, `limit` (`1..100`) | `200` : relevés filtrés · `404` : ville/condition inconnue · `422` : `limit` invalide |
| `GET /stats` | **Métier** | `city` (optionnel) | `200` : agrégats (min/moy/max temp., humidité, précip., vent, conditions) · `404` : ville inconnue |

### 3.2 Gestion des erreurs
- **Ressource absente (`404 Not Found`)** : si `city=Atlantis` ou une condition inexistante est demandée, l'API retourne un JSON explicite indiquant la liste des villes disponibles.
- **Validation des paramètres (`422 Unprocessable Entity`)** : assurée automatiquement par FastAPI/Pydantic (ex. `limit=0` ou `limit=999`).
- **Exception interne (`500`)** : interceptée dans le middleware afin d'être tout de même comptabilisée dans Prometheus.

---

## 4. Conteneurisation et architecture Docker Compose

### 4.1 Architecture de la stack

```mermaid
flowchart LR
    Client["Client / Script de trafic"] -->|"http://localhost:8080"| API["API FastAPI<br/>(api:8000)"]
    Prom["Prometheus<br/>(prometheus:9090)"] -->|"GET /metrics (5s)"| API
    Grafana["Grafana<br/>(grafana:3000)"] -->|"PromQL<br/>http://prometheus:9090"| Prom
```

### 4.2 Choix techniques du `Dockerfile`
- **Image de base versionnée** : `python:3.12-slim` (légère et reproductible).
- **Écoute réseau** : `uvicorn app.main:app --host 0.0.0.0 --port 8000` (port interne `8000`, publié sur `127.0.0.1:8080`).
- **Sécurité** : exécution sous un utilisateur non-root (`appuser`).
- **Hygiène du contexte** : `.dockerignore` exclut `.git`, `.venv`, `docs/`, `scripts/`, `monitoring/` et les fichiers Markdown.
- **Healthcheck intégré** : vérification régulière de `http://127.0.0.1:8000/health` avec la bibliothèque standard Python (`urllib.request`).

### 4.3 Orchestration (`compose.yaml`)
Les trois services communiquent sur un réseau bridge interne dédié (`monitoring_net`) en utilisant uniquement leurs **noms de services** (`api:8000`, `http://prometheus:9090`) et jamais `localhost`. Les ports publiés vers l'hôte sont restreints à `127.0.0.1` pour la démonstration :

| Service | Image / Tag | Port hôte | Port interne | Rôle |
|---|---|---|---|---|
| `api` | `weather-cloud-api:1.0.0` | `127.0.0.1:8080` | `8000` | Service métier FastAPI |
| `prometheus` | `prom/prometheus:v2.55.1` | `127.0.0.1:9090` | `9090` | Collecte TSDB toutes les 5 s |
| `grafana` | `grafana/grafana:11.4.0` | `127.0.0.1:3000` | `3000` | Tableaux de bord auto-provisionnés |

Les variables locales optionnelles (ports, identifiants Grafana) sont documentées dans `.env.example` ; aucun fichier `.env` ni secret n'est versionné.

---

## 5. Observabilité : Prometheus et Grafana

### 5.1 Instrumentation de l'API
Un middleware HTTP dans `app/main.py` alimente deux métriques Prometheus :
- **`http_requests_total`** (compteur) avec les labels `method`, `endpoint` et `status`.
- **`http_request_duration_seconds`** (histogramme en secondes) avec les labels `method` et `endpoint`, et des buckets adaptés aux temps de réponse locaux (`1 ms` à `5 s`).

Bonnes pratiques appliquées :
- **Exclusion des scrapes** : les routes techniques (`/metrics`, `/health`, `/docs`, `/redoc`, `/openapi.json`, `/favicon.ico`) sont exclues afin de ne pas fausser le trafic métier mesuré.
- **Faible cardinalité** : le label `endpoint` utilise le modèle de route FastAPI (`/weather`, `/stats` ou `unmatched`), sans jamais intégrer d'URL brute, d'adresse IP ni de paramètre de requête.

### 5.2 Collecte Prometheus
Le fichier [`monitoring/prometheus.yml`](../monitoring/prometheus.yml) définit un job `api` qui collecte `http://api:8000/metrics` toutes les **5 secondes**.

### 5.3 Provisioning Grafana et requêtes PromQL
La source de données Prometheus (`http://prometheus:9090`) et le dashboard **Weather Cloud API — Monitoring** sont **auto-provisionnés** via `monitoring/grafana/provisioning/` et `monitoring/grafana/dashboards/weather-api-dashboard.json` (le JSON reste aussi réimportable manuellement).

| Panneau Grafana | Unité | Requête PromQL |
|---|---|---|
| Trafic (`req/s`) | `reqps` | `sum(rate(http_requests_total{job="api"}[1m]))` |
| Erreurs HTTP (`4xx` et `5xx`) | `reqps` | `sum(rate(http_requests_total{job="api",status=~"[45].."}[1m]))` |
| Latence p95 | `s` | `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{job="api"}[1m])))` |

---

## 6. Validation expérimentale et analyse des résultats

### 6.1 Test fumée et scénario de trafic
Le script [`scripts/traffic_demo.py`](../scripts/traffic_demo.py) (Python standard, sans dépendance externe) exécute d'abord un test fumée puis génère un trafic mixte (valide + invalide).

Résultat obtenu lors de la démonstration sur la stack Docker (`http://localhost:8080`) :
- **Test fumée** : **6/6 `[OK]`** (`/health` → `200`, `/weather?city=Angers&limit=3` → `200`, `/stats?city=Paris` → `200`, `/weather?city=Atlantis` → `404`, `/weather?limit=0` → `422`, `/metrics` → `200`).
- **Scénario de trafic (`75,62 s`)** :
  - **37 requêtes** envoyées (`0,49 req/s` effectifs), **0 erreur réseau**.
  - Répartition des statuts : **`200` : 25** · **`404` : 7** · **`422` : 5**.

> *Note technique* : le débit effectif de `0,49 req/s` (inférieur à la cible nominale de `2,5 req/s`) s'explique par la latence de résolution `localhost` IPv6/IPv4 de `urllib` sous Windows. La latence interne réelle mesurée côté API par Prometheus reste de l'ordre de quelques millisecondes.

### 6.2 Preuve de collecte Prometheus (`api` = `UP`)

![Cible Prometheus api UP](./prometheus-targets.png)

L'interface **Targets** confirme l'état **`UP` (`1/1`)** sur `http://api:8000/metrics`, avec une durée de scrape de **`1,7 ms`** et aucune erreur.

### 6.3 Preuve Grafana et interprétation des trois panneaux

![Dashboard Grafana avec les trois panneaux](./grafana-dashboard.jpg)

1. **Trafic (`req/s`)** : la courbe bleue monte autour de **20:15** jusqu'à un pic de **~0,46 req/s**, en cohérence directe avec le débit effectif du script (`0,49 req/s`), puis retombe à **0 req/s** dès la fin du scénario. L'absence de bruit de fond confirme l'exclusion des scrapes `/metrics`.
2. **Erreurs HTTP (`4xx/5xx`, `req/s`)** : la courbe rouge suit la même fenêtre temporelle avec un pic à **~0,18 req/s**, causé par les 12 requêtes volontairement invalides (`7 × 404` et `5 × 422`), ce qui représente environ **32 %** des requêtes du scénario.
3. **Latence p95 (secondes)** : la courbe orange atteint **~21 ms** au tout début du scénario (mise en chauffe initiale des connexions et du processus), puis décroît rapidement et se stabilise autour de **1 à 2 ms** grâce au chargement du CSV en mémoire au démarrage.

---

## 7. Démarche Git, qualité et reproductibilité

Le projet a été construit **étape par étape**, chaque jalon faisant l'objet d'un commit atomique respectant la convention *Conventional Commits* et poussé immédiatement sur GitHub :

| Commit | Étape / Contenu |
|---|---|
| `cb630dd` | `chore: init repository and gitignore` |
| `575f0bb` | `feat(data): add synthetic weather demo dataset and source documentation` |
| `68bc96d` | `feat(api): add fastapi weather endpoints, error handling and healthcheck` |
| `59d39fe` | `feat(metrics): instrument business routes for prometheus` |
| `b88d03c` | `feat(docker): add dockerfile, compose stack and prometheus scrape config` |
| `4941d33` | `feat(monitoring): add grafana provisioning and 3-panel dashboard` |
| `fa11000` | `feat(scripts): add smoke test and traffic generator` |
| `515fad9` | `docs: add complete readme, screenshots and metrics interpretation` (**tag `v1.0`**) |

### Cycle de vie complet depuis un clone propre
```bash
git clone https://github.com/WiemBenMsahel/weather-cloud-api.git
cd weather-cloud-api
docker compose config
docker compose up --build -d
docker compose ps
python scripts/traffic_demo.py
docker compose down
```

---

## 8. Bilan et perspectives d'évolution

### Synthèse par rapport au barème (/20)

| Bloc | Points | Éléments vérifiés |
|---|---|---|
| **API** | /3 | Routes `/weather` et `/stats` exploitant le CSV, erreurs `404`/`422`, `/health` (`200`) |
| **Données** | /2 | `data/weather_demo.csv` synthétique identifié, sources & licences documentées, sans jeton |
| **Docker** | /4 | `Dockerfile` et dépendances fixés, 3 services Compose, réseau interne, arrêt `docker compose down` |
| **Prometheus** | /4 | `/metrics` exploitable, scrapes exclus, cible `api` `UP`, compteur par `status`, histogramme |
| **Grafana** | /3 | Provisioning auto + JSON réimportable, 3 panneaux alimentés avec unités et interprétation |
| **GitHub** | /4 | Dépôt public, `README.md` complet, script de rejeu, preuves dans `docs/`, aucun secret |

### Perspectives d'évolution possibles
- Connecter un mode optionnel sur l'API réelle **Open-Meteo** tout en conservant le mode démo hors-ligne.
- Ajouter une suite de tests automatisés avec **`pytest`** et une pipeline **GitHub Actions** (lint, tests, validation `docker compose config` et build d'image).
- Enrichir l'observabilité avec des **alertes Prometheus** (ex. taux d'erreurs > 5 %) et un déploiement cloud managé (Cloud Run + OpenTofu).
