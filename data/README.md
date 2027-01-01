# Données — Mode démo sans compte ni jeton

## Fichier fourni : `weather_demo.csv`
- **Nature** : échantillon **synthétique** de démonstration (50 relevés journaliers, 5 villes françaises : Angers, Paris, Lyon, Marseille, Bordeaux).
- **Objectif** : permettre le démarrage immédiat de l'API sans compte, jeton ni accès réseau externe.
- **Aucune donnée personnelle** n'est présente.

## Schéma des colonnes
| Colonne | Type | Unité / Valeurs |
|---|---|---|
| `date` | date (ISO 8601) | `YYYY-MM-DD` |
| `city` | string | Nom de la ville |
| `temp_c` | float | Température moyenne en °C |
| `humidity_pct` | integer | Humidité relative en % |
| `precipitation_mm` | float | Précipitations journalières en mm |
| `wind_kmh` | float | Vent moyen en km/h |
| `condition` | string | `sunny`, `partly_cloudy`, `cloudy`, `rain` |

## Source de référence et licence pour des données complètes
Les données réelles équivalentes ne sont pas redistribuées ici. Pour remplacer l'échantillon de démo par des données réelles :
- **Météo-France (Open Data)** : https://meteo.data.gouv.fr/ — Licence Ouverte 2.0 (Etalab), réutilisation libre avec mention de la source.
- **Open-Meteo** : https://open-meteo.com/ — données ouvertes sans clé API pour usage non commercial (CC BY 4.0, attribution requise).

Date de création du schéma de démo : 2027-01-01.
