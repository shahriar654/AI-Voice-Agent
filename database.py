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
    """Create the single-restaurant SQLite schema (tables, menu, FAQs, profile, reservations)."""
    with get_connection() as conn:
        # Cleanly migrate if an old multi-restaurant 'restaurants' table exists.
        old = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='restaurants'"
        ).fetchone()
        if old:
            conn.execute("DROP TABLE IF EXISTS reservations")
            conn.execute("DROP TABLE IF EXISTS restaurants")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS restaurant_profile (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tables (
                table_number INTEGER PRIMARY KEY,
                zone TEXT NOT NULL,
                capacity INTEGER NOT NULL,
                accessible INTEGER NOT NULL DEFAULT 1,
                features TEXT NOT NULL DEFAULT ''
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS menu_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                price_usd REAL NOT NULL,
                spice_level TEXT NOT NULL DEFAULT 'none',
                dietary_tags_json TEXT NOT NULL DEFAULT '[]',
                is_popular INTEGER NOT NULL DEFAULT 0,
                available INTEGER NOT NULL DEFAULT 1
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS faqs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reservations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_number INTEGER NOT NULL,
                date TEXT NOT NULL DEFAULT 'today',
                time TEXT NOT NULL,
                party_size INTEGER NOT NULL,
                customer_name TEXT NOT NULL DEFAULT 'Guest',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (table_number) REFERENCES tables (table_number)
            );
            """
        )
        conn.commit()


def seed_db() -> bool:
    """Seed SQLite from restaurants_synthetic.json if restaurant_profile is empty."""
    with get_connection() as conn:
        exists = conn.execute("SELECT COUNT(*) FROM restaurant_profile").fetchone()[0]
        if exists > 0:
            return False

        if not SEED_FILE.exists():
            raise FileNotFoundError(
                f"Seed file not found at {SEED_FILE}. Place restaurants_synthetic.json next to database.py."
            )

        with open(SEED_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        profile_sections = {
            "overview": {
                "restaurant_id": data["restaurant_id"],
                "restaurant_name": data["restaurant_name"],
                "tagline": data["tagline"],
                "cuisine": data["cuisine"],
                "price_range": data["price_range"],
                "rating": data["rating"],
                "review_count": data["review_count"],
                "avg_meal_price_usd": data["avg_meal_price_usd"],
                "opening_year": data["opening_year"],
                "contact": data["contact"],
                "staff": data["staff"],
            },
            "amenities": data["amenities"],
            "hours": data["hours"],
            "policies": data["policies"],
            "services": data["services"],
        }
        conn.executemany(
            "INSERT OR REPLACE INTO restaurant_profile (key, value_json) VALUES (?, ?)",
            [(k, json.dumps(v)) for k, v in profile_sections.items()],
        )

        conn.executemany(
            """
            INSERT OR REPLACE INTO tables (table_number, zone, capacity, accessible, features)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    t["table_number"],
                    t["zone"],
                    t["capacity"],
                    1 if t.get("accessible", True) else 0,
                    t.get("features", ""),
                )
                for t in data["tables"]
            ],
        )

        conn.executemany(
            """
            INSERT INTO menu_items (
                category, name, description, price_usd, spice_level,
                dietary_tags_json, is_popular, available
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    m["category"],
                    m["name"],
                    m["description"],
                    m["price_usd"],
                    m.get("spice_level", "none"),
                    json.dumps(m.get("dietary_tags", [])),
                    1 if m.get("is_popular") else 0,
                    1 if m.get("available", True) else 0,
                )
                for m in data["menu"]
            ],
        )

        conn.executemany(
            "INSERT INTO faqs (topic, question, answer) VALUES (?, ?, ?)",
            [(q["topic"], q["question"], q["answer"]) for q in data["faqs"]],
        )

        conn.executemany(
            """
            INSERT INTO reservations (table_number, date, time, party_size, customer_name, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    r["table_number"],
                    r.get("date", "today"),
                    r["time"],
                    r["party_size"],
                    r["customer_name"],
                    r.get("notes", ""),
                )
                for r in data.get("initial_reservations", [])
            ],
        )
        conn.commit()
        return True


def get_counts() -> dict:
    """Return row counts for all tables in restaurant.db."""
    with get_connection() as conn:
        return {
            "tables": conn.execute("SELECT COUNT(*) FROM tables").fetchone()[0],
            "menu_items": conn.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0],
            "faqs": conn.execute("SELECT COUNT(*) FROM faqs").fetchone()[0],
            "reservations": conn.execute("SELECT COUNT(*) FROM reservations").fetchone()[0],
        }
