"""Couche de stockage SQLite indexée pour les relevés météo de démonstration."""

from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from typing import Any


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS weather_records (
    date TEXT NOT NULL,
    city TEXT NOT NULL,
    temp_c REAL NOT NULL,
    humidity_pct INTEGER NOT NULL,
    precipitation_mm REAL NOT NULL,
    wind_kmh REAL NOT NULL,
    condition TEXT NOT NULL,
    PRIMARY KEY (city, date)
);
CREATE INDEX IF NOT EXISTS idx_weather_city ON weather_records (city COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_weather_date ON weather_records (date);
CREATE INDEX IF NOT EXISTS idx_weather_condition ON weather_records (condition COLLATE NOCASE);
"""


def build_sqlite_db(csv_path: Path, db_path: Path) -> int:
    """(Re)construit la base SQLite indexée à partir du fichier CSV de démonstration."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Fichier CSV introuvable : {csv_path}")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[Any, ...]] = []
    with csv_path.open(mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(
                (
                    row["date"].strip(),
                    row["city"].strip(),
                    float(row["temp_c"]),
                    int(row["humidity_pct"]),
                    float(row["precipitation_mm"]),
                    float(row["wind_kmh"]),
                    row["condition"].strip(),
                )
            )

    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.execute("DELETE FROM weather_records")
        conn.executemany(
            """
            INSERT INTO weather_records
                (date, city, temp_c, humidity_pct, precipitation_mm, wind_kmh, condition)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()
    return len(rows)


class WeatherStore:
    """Accès SQLite indexé (lecture seule en exécution nominale)."""

    def __init__(self, db_path: Path, csv_fallback_path: Path | None = None) -> None:
        self.db_path = db_path
        if not self.db_path.exists() and csv_fallback_path is not None:
            build_sqlite_db(csv_fallback_path, self.db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(f"Base SQLite introuvable : {self.db_path}")

    def _connect(self) -> sqlite3.Connection:
        uri = f"file:{self.db_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def count(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM weather_records").fetchone()
            return int(row["cnt"])

    def available_cities(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT city FROM weather_records ORDER BY city ASC"
            ).fetchall()
            return [str(r["city"]) for r in rows]

    def cities_summary(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    city,
                    COUNT(*) AS records,
                    MIN(date) AS date_min,
                    MAX(date) AS date_max,
                    ROUND(AVG(temp_c), 2) AS temp_avg_c
                FROM weather_records
                GROUP BY city
                ORDER BY city ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def query_weather(
        self,
        city: str | None = None,
        condition: str | None = None,
        limit: int = 10,
    ) -> tuple[list[dict[str, Any]], int]:
        """Retourne (lignes limitées, nombre total correspondant aux filtres)."""
        clauses: list[str] = []
        params: list[Any] = []
        if city is not None:
            clauses.append("city = ? COLLATE NOCASE")
            params.append(city.strip())
        if condition is not None:
            clauses.append("condition = ? COLLATE NOCASE")
            params.append(condition.strip())

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as conn:
            total = int(
                conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM weather_records {where_sql}",
                    params,
                ).fetchone()["cnt"]
            )
            rows = conn.execute(
                f"""
                SELECT date, city, temp_c, humidity_pct, precipitation_mm, wind_kmh, condition
                FROM weather_records
                {where_sql}
                ORDER BY city ASC, date ASC
                LIMIT ?
                """,
                [*params, limit],
            ).fetchall()
            return [dict(r) for r in rows], total

    def get_records(self, city: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if city is not None:
                rows = conn.execute(
                    """
                    SELECT date, city, temp_c, humidity_pct, precipitation_mm, wind_kmh, condition
                    FROM weather_records
                    WHERE city = ? COLLATE NOCASE
                    ORDER BY date ASC
                    """,
                    (city.strip(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT date, city, temp_c, humidity_pct, precipitation_mm, wind_kmh, condition
                    FROM weather_records
                    ORDER BY city ASC, date ASC
                    """
                ).fetchall()
            return [dict(r) for r in rows]
