"""Script de test fumée et de génération de trafic pour Weather Cloud API.

Utilise uniquement la bibliothèque standard Python (aucune dépendance requise).

Exemples :
    # Test fumée rapide (valide + invalide)
    python scripts/traffic_demo.py --smoke-only

    # Scénario complet (~75 s à 2.5 req/s pour alimenter les 3 panneaux Grafana)
    python scripts/traffic_demo.py
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import urllib.error
import urllib.request
from collections import Counter

DEFAULT_BASE_URL = "http://127.0.0.1:8080"

VALID_PATHS = [
    "/cities",
    "/weather?city=Angers&limit=5",
    "/weather?city=Paris&limit=3",
    "/weather?city=Lyon&condition=sunny&limit=5",
    "/weather?city=Marseille&limit=10",
    "/weather?city=Bordeaux&condition=rain&limit=5",
    "/stats?city=Angers",
    "/stats?city=Paris",
    "/stats?city=Lyon",
    "/stats?city=Marseille",
    "/stats?city=Bordeaux",
    "/stats",
    "/compare?city1=Angers&city2=Marseille",
    "/compare?city1=Paris&city2=Lyon",
]

INVALID_PATHS = [
    "/weather?city=Atlantis",
    "/stats?city=VilleInconnue",
    "/weather?city=Angers&condition=tornado",
    "/weather?limit=0",
    "/weather?limit=999",
    "/compare?city1=Angers&city2=Angers",
    "/compare?city1=Angers&city2=Atlantis",
]


def http_get(base_url: str, path: str, timeout: float = 5.0) -> tuple[int, str]:
    """Effectue un GET HTTP et retourne (code_statut, corps)."""
    url = f"{base_url.rstrip('/')}{path}"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        return err.code, err.read().decode("utf-8", errors="replace")


def run_smoke_test(base_url: str) -> bool:
    """Exécute un test fumée vérifiant les cas nominaux et les erreurs 4xx."""
    checks = [
        ("Santé API", "/health", 200),
        ("Liste des villes", "/cities", 200),
        ("Liste météo (Angers)", "/weather?city=Angers&limit=3", 200),
        ("Statistiques (Paris)", "/stats?city=Paris", 200),
        ("Comparaison (Angers/Mars.)", "/compare?city1=Angers&city2=Marseille", 200),
        ("Comparaison identique (400)", "/compare?city1=Angers&city2=Angers", 400),
        ("Ville inconnue (404)", "/weather?city=Atlantis", 404),
        ("Limite invalide (422)", "/weather?limit=0", 422),
        ("Métriques Prometheus", "/metrics", 200),
    ]

    print(f"=== Test fumée sur {base_url} ===")
    all_ok = True
    for label, path, expected in checks:
        try:
            status, body = http_get(base_url, path)
        except Exception as exc:  # noqa: BLE001
            print(f"  [KO] {label:<26} {path} -> erreur réseau: {exc}")
            all_ok = False
            continue

        ok = status == expected
        all_ok = all_ok and ok
        tag = "OK" if ok else "KO"
        preview = body.strip().replace("\n", " ")
        if len(preview) > 90:
            preview = preview[:87] + "..."
        print(f"  [{tag}] {label:<26} {status} (attendu {expected}) | {preview}")

    print()
    return all_ok


def run_traffic(base_url: str, duration_s: int, rps: float, error_ratio: float) -> None:
    """Génère du trafic mixte (valide + invalide) pour alimenter Grafana."""
    interval = 1.0 / rps
    deadline = time.monotonic() + duration_s
    started_at = time.monotonic()
    status_counts: Counter[int] = Counter()
    errors_network = 0
    total = 0

    print(
        f"=== Génération de trafic : {duration_s}s | ~{rps:.1f} req/s | "
        f"~{int(error_ratio * 100)}% d'erreurs 4xx ==="
    )

    rng = random.Random(42)
    while time.monotonic() < deadline:
        t0 = time.monotonic()
        is_error = rng.random() < error_ratio
        path = rng.choice(INVALID_PATHS if is_error else VALID_PATHS)

        try:
            status, _ = http_get(base_url, path)
            status_counts[status] += 1
        except Exception:  # noqa: BLE001
            errors_network += 1

        total += 1
        if total % 20 == 0:
            elapsed = time.monotonic() - started_at
            summary = ", ".join(f"{code}:{cnt}" for code, cnt in sorted(status_counts.items()))
            print(f"  t={elapsed:5.1f}s | envoyées={total:3d} | statuts=[{summary}]")

        sleep_time = interval - (time.monotonic() - t0)
        if sleep_time > 0:
            time.sleep(sleep_time)

    elapsed = time.monotonic() - started_at
    effective_rps = total / elapsed if elapsed > 0 else 0.0
    print("\n=== Résumé du scénario ===")
    print(json.dumps(
        {
            "duration_s": round(elapsed, 2),
            "total_requests": total,
            "effective_rps": round(effective_rps, 2),
            "status_counts": dict(sorted(status_counts.items())),
            "network_errors": errors_network,
        },
        indent=2,
    ))
    print(
        "\nOuvrez ensuite :\n"
        "  - Prometheus Targets : http://localhost:9090/targets (cible api = UP)\n"
        "  - Grafana Dashboard  : http://localhost:3000 (Weather Cloud API — Monitoring)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Test fumée et trafic pour Weather Cloud API.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="URL de base de l'API.")
    parser.add_argument("--duration", type=int, default=75, help="Durée du trafic en secondes.")
    parser.add_argument("--rps", type=float, default=2.5, help="Requêtes par seconde.")
    parser.add_argument(
        "--error-ratio",
        type=float,
        default=0.25,
        help="Proportion de requêtes invalides (0.0 à 1.0).",
    )
    parser.add_argument(
        "--smoke-only",
        action="store_true",
        help="Exécute uniquement le test fumée sans générer de trafic continu.",
    )
    args = parser.parse_args()

    smoke_ok = run_smoke_test(args.base_url)
    if not smoke_ok:
        print("Le test fumée a échoué. Vérifiez que la stack Docker est démarrée.")
        return 1

    if not args.smoke_only:
        run_traffic(args.base_url, args.duration, args.rps, args.error_ratio)

    return 0


if __name__ == "__main__":
    sys.exit(main())
