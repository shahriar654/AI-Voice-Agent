import json

from database import get_connection


def get_restaurant_info(section: str = "all") -> dict:
    """Get Blue Garden's details from SQLite.

    Args:
        section: One of 'all', 'overview', 'hours', 'policies', 'amenities', or 'services'.
    """
    key = section.strip().lower()
    with get_connection() as conn:
        if key in ("", "all"):
            rows = conn.execute("SELECT key, value_json FROM restaurant_profile").fetchall()
            return {r["key"]: json.loads(r["value_json"]) for r in rows}
        row = conn.execute(
            "SELECT value_json FROM restaurant_profile WHERE key = ?", (key,)
        ).fetchone()
    if not row:
        return {"found": False, "reason": f"Unknown section '{section}'."}
    return {key: json.loads(row["value_json"])}


def search_menu(
    query: str = "",
    category: str = "",
    dietary_tag: str = "",
    max_price: float = 0.0,
) -> dict:
    """Search Blue Garden's menu by keyword, category, dietary tag, or max price.

    Args:
        query: Dish name or ingredient keyword (e.g., 'salmon', 'pizza', 'spicy').
        category: Category filter (e.g., 'Starters', 'Mains', 'Desserts', 'Drinks').
        dietary_tag: Dietary filter (e.g., 'vegan', 'vegetarian', 'halal', 'gluten-free', 'nut-free').
        max_price: Maximum USD price (0 means no price limit).
    """
    clauses = ["available = 1"]
    params: list = []

    if query.strip():
        q = f"%{query.strip().lower()}%"
        clauses.append("(LOWER(name) LIKE ? OR LOWER(description) LIKE ? OR LOWER(spice_level) LIKE ?)")
        params.extend([q, q, q])
    if category.strip():
        clauses.append("LOWER(category) LIKE ?")
        params.append(f"%{category.strip().lower()}%")
    if max_price and max_price > 0:
        clauses.append("price_usd <= ?")
        params.append(float(max_price))

    where_sql = f"WHERE {' AND '.join(clauses)}"
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM menu_items {where_sql} ORDER BY is_popular DESC, category ASC, price_usd ASC",
            params,
        ).fetchall()

    tag_filter = dietary_tag.strip().lower()
    items = []
    for r in rows:
        tags = json.loads(r["dietary_tags_json"])
        if tag_filter and tag_filter not in [t.lower() for t in tags]:
            continue
        items.append(
            {
                "name": r["name"],
                "category": r["category"],
                "description": r["description"],
                "price_usd": r["price_usd"],
                "spice_level": r["spice_level"],
                "dietary_tags": tags,
                "is_popular": bool(r["is_popular"]),
            }
        )

    return {"total_matches": len(items), "items": items[:12]}


def search_faqs(query: str) -> dict:
    """Search Blue Garden's FAQs by topic or keyword (parking, pets, halal, delivery, etc.)."""
    q = f"%{query.strip().lower()}%"
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT topic, question, answer
            FROM faqs
            WHERE LOWER(topic) LIKE ? OR LOWER(question) LIKE ? OR LOWER(answer) LIKE ?
            LIMIT 5
            """,
            (q, q, q),
        ).fetchall()
    return {"matches": [dict(r) for r in rows]}


def list_tables(min_capacity: int = 1, zone: str = "") -> dict:
    """List Blue Garden's tables filtered by minimum seat capacity or seating zone.

    Args:
        min_capacity: Minimum seats needed.
        zone: Optional zone ('window', 'booth', 'patio', 'center', 'private_room').
    """
    clauses = ["capacity >= ?"]
    params: list = [max(1, min_capacity)]
    if zone.strip():
        clauses.append("LOWER(zone) LIKE ?")
        params.append(f"%{zone.strip().lower()}%")

    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM tables WHERE {' AND '.join(clauses)} ORDER BY capacity ASC, table_number ASC",
            params,
        ).fetchall()
    return {
        "tables": [
            {
                "table_number": r["table_number"],
                "zone": r["zone"],
                "capacity": r["capacity"],
                "accessible": bool(r["accessible"]),
                "features": r["features"],
            }
            for r in rows
        ]
    }


def check_availability(
    time: str,
    party_size: int = 2,
    table_number: int = 0,
    date: str = "today",
) -> dict:
    """Check if a specific table (or any suitable table) is free at a 24-hour HH:MM time.

    Args:
        time: 24-hour time in HH:MM format (e.g., '16:30' for 4:30 pm).
        party_size: Number of guests.
        table_number: Specific table number (1-16), or 0 to find any matching open table.
        date: Date string such as 'today' or 'YYYY-MM-DD'.
    """
    clean_time = time.strip()
    clean_date = date.strip().lower() or "today"

    with get_connection() as conn:
        if table_number and table_number > 0:
            tbl = conn.execute(
                "SELECT * FROM tables WHERE table_number = ?", (table_number,)
            ).fetchone()
            if not tbl:
                return {"available": False, "reason": f"Table {table_number} does not exist (tables are 1 to 16)."}
            if party_size > tbl["capacity"]:
                return {
                    "available": False,
                    "table_number": table_number,
                    "reason": f"Table {table_number} only seats up to {tbl['capacity']} guests.",
                }
            conflict = conn.execute(
                "SELECT customer_name FROM reservations WHERE table_number = ? AND date = ? AND time = ?",
                (table_number, clean_date, clean_time),
            ).fetchone()
            if conflict:
                return {
                    "available": False,
                    "table_number": table_number,
                    "date": clean_date,
                    "time": clean_time,
                    "reason": f"Table {table_number} is already booked at {clean_time} on {clean_date}.",
                }
            return {
                "available": True,
                "table_number": tbl["table_number"],
                "zone": tbl["zone"],
                "capacity": tbl["capacity"],
                "features": tbl["features"],
                "date": clean_date,
                "time": clean_time,
            }

        open_rows = conn.execute(
            """
            SELECT * FROM tables
            WHERE capacity >= ?
              AND table_number NOT IN (
                  SELECT table_number FROM reservations WHERE date = ? AND time = ?
              )
            ORDER BY capacity ASC, table_number ASC
            """,
            (party_size, clean_date, clean_time),
        ).fetchall()

    if not open_rows:
        return {
            "available": False,
            "date": clean_date,
            "time": clean_time,
            "party_size": party_size,
            "reason": f"No tables for {party_size} guests are open at {clean_time} on {clean_date}.",
        }

    return {
        "available": True,
        "date": clean_date,
        "time": clean_time,
        "party_size": party_size,
        "open_tables": [
            {
                "table_number": r["table_number"],
                "zone": r["zone"],
                "capacity": r["capacity"],
                "features": r["features"],
            }
            for r in open_rows[:5]
        ],
    }


def reserve_table(
    time: str,
    party_size: int = 2,
    customer_name: str = "Guest",
    table_number: int = 0,
    date: str = "today",
    notes: str = "",
) -> dict:
    """Book a specific table (or best-fitting open table if table_number=0) in SQLite."""
    clean_time = time.strip()
    clean_date = date.strip().lower() or "today"
    clean_name = customer_name.strip() or "Guest"

    status = check_availability(clean_time, party_size, table_number, clean_date)
    if not status.get("available"):
        return {"success": False, "reason": status.get("reason", "Requested table is unavailable.")}

    chosen_table = (
        status["table_number"]
        if table_number and table_number > 0
        else status["open_tables"][0]["table_number"]
    )

    with get_connection() as conn:
        tbl = conn.execute(
            "SELECT * FROM tables WHERE table_number = ?", (chosen_table,)
        ).fetchone()
        cursor = conn.execute(
            """
            INSERT INTO reservations (table_number, date, time, party_size, customer_name, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (chosen_table, clean_date, clean_time, party_size, clean_name, notes.strip()),
        )
        conn.commit()
        res_id = cursor.lastrowid

    return {
        "success": True,
        "booking": {
            "id": res_id,
            "table_number": chosen_table,
            "zone": tbl["zone"],
            "capacity": tbl["capacity"],
            "date": clean_date,
            "time": clean_time,
            "party_size": party_size,
            "customer_name": clean_name,
            "notes": notes.strip(),
        },
        "message": (
            f"Booked table {chosen_table} ({tbl['zone']}) for {party_size} guests "
            f"at {clean_time} on {clean_date} under {clean_name}."
        ),
    }


def cancel_reservation(customer_name: str, time: str = "", table_number: int = 0) -> dict:
    """Cancel a reservation matching the customer's name (and optional time or table number)."""
    clauses = ["LOWER(customer_name) LIKE ?"]
    params: list = [f"%{customer_name.strip().lower()}%"]
    if time.strip():
        clauses.append("time = ?")
        params.append(time.strip())
    if table_number and table_number > 0:
        clauses.append("table_number = ?")
        params.append(table_number)

    with get_connection() as conn:
        row = conn.execute(
            f"SELECT * FROM reservations WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT 1",
            params,
        ).fetchone()
        if not row:
            return {"cancelled": False, "reason": "No matching reservation found."}
        conn.execute("DELETE FROM reservations WHERE id = ?", (row["id"],))
        conn.commit()

    return {
        "cancelled": True,
        "message": (
            f"Cancelled table {row['table_number']} at {row['time']} "
            f"on {row['date']} for {row['customer_name']}."
        ),
    }


def list_reservations(date: str = "") -> list[dict]:
    """List saved reservations from SQLite, optionally filtered by date."""
    with get_connection() as conn:
        if date.strip():
            rows = conn.execute(
                """
                SELECT r.id, r.table_number, t.zone, r.date, r.time,
                       r.party_size, r.customer_name, r.notes, r.created_at
                FROM reservations r
                JOIN tables t ON t.table_number = r.table_number
                WHERE LOWER(r.date) = LOWER(?)
                ORDER BY r.date ASC, r.time ASC, r.table_number ASC
                """,
                (date.strip(),),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.id, r.table_number, t.zone, r.date, r.time,
                       r.party_size, r.customer_name, r.notes, r.created_at
                FROM reservations r
                JOIN tables t ON t.table_number = r.table_number
                ORDER BY r.id DESC
                """
            ).fetchall()
    return [dict(row) for row in rows]
