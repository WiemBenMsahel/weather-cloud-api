"""Génère la base SQLite indexée à partir du CSV de démonstration."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.storage import build_sqlite_db  # noqa: E402


def main() -> int:
    csv_path = ROOT_DIR / "data" / "weather_demo.csv"
    db_path = ROOT_DIR / "data" / "weather_demo.db"
    count = build_sqlite_db(csv_path, db_path)
    print(f"Base SQLite créée : {db_path} ({count} relevés indexés)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
