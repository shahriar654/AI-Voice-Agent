import json
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).parent
DB_FILE = BASE_DIR / "restaurant.db"
SEED_FILE = BASE_DIR / "restaurants_synthetic.json"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    """Create restaurants and reservations tables if they do not exist."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS restaurants (
                restaurant_id TEXT PRIMARY KEY,
                restaurant_name TEXT NOT NULL,
                location TEXT NOT NULL,
                cuisine TEXT NOT NULL,
                price_range TEXT,
                rating REAL,
                review_count INTEGER,
                avg_meal_price_usd REAL,
                seating_capacity INTEGER,
                delivery_available INTEGER NOT NULL DEFAULT 0,
                opening_year INTEGER,
                monthly_revenue_usd REAL,
                monthly_operating_costs_usd REAL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                restaurant_id TEXT NOT NULL,
                time TEXT NOT NULL,
                party_size INTEGER NOT NULL,
                customer_name TEXT NOT NULL DEFAULT 'Guest',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (restaurant_id) REFERENCES restaurants (restaurant_id)
            );
            """
        )
        conn.commit()


def seed_db() -> int:
    """Load restaurants_synthetic.json into SQLite once if the table is empty."""
    with get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        if count > 0:
            return 0

        if not SEED_FILE.exists():
            raise FileNotFoundError(
                f"Seed file not found at {SEED_FILE}. Place restaurants_synthetic.json next to database.py."
            )

        with open(SEED_FILE, "r", encoding="utf-8") as f:
            records = json.load(f)

        conn.executemany(
            """
            INSERT OR IGNORE INTO restaurants (
                restaurant_id,
                restaurant_name,
                location,
                cuisine,
                price_range,
                rating,
                review_count,
                avg_meal_price_usd,
                seating_capacity,
                delivery_available,
                opening_year,
                monthly_revenue_usd,
                monthly_operating_costs_usd
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["restaurant_id"],
                    r["restaurant_name"],
                    r["location"],
                    r["cuisine"],
                    r.get("price_range"),
                    r.get("rating"),
                    r.get("review_count"),
                    r.get("avg_meal_price_usd"),
                    r.get("seating_capacity"),
                    1 if r.get("delivery_available") else 0,
                    r.get("opening_year"),
                    r.get("monthly_revenue_usd"),
                    r.get("monthly_operating_costs_usd"),
                )
                for r in records
            ],
        )
        conn.commit()
        return len(records)


def get_counts() -> dict:
    """Return total restaurants and reservations stored in SQLite."""
    with get_connection() as conn:
        restaurants = conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0]
        reservations = conn.execute("SELECT COUNT(*) FROM reservations").fetchone()[0]
    return {"restaurants": restaurants, "reservations": reservations}
