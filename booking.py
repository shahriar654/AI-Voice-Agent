from database import get_connection


def _public_restaurant(row) -> dict:
    """Return customer-facing restaurant fields (omits internal revenue/cost columns)."""
    return {
        "restaurant_id": row["restaurant_id"],
        "restaurant_name": row["restaurant_name"],
        "location": row["location"],
        "cuisine": row["cuisine"],
        "price_range": row["price_range"],
        "rating": row["rating"],
        "review_count": row["review_count"],
        "avg_meal_price_usd": row["avg_meal_price_usd"],
        "seating_capacity": row["seating_capacity"],
        "delivery_available": bool(row["delivery_available"]),
        "opening_year": row["opening_year"],
    }


def _find_restaurant_row(conn, query: str):
    q = query.strip().lower()
    row = conn.execute(
        """
        SELECT * FROM restaurants
        WHERE LOWER(restaurant_id) = ? OR LOWER(restaurant_name) = ?
        LIMIT 1
        """,
        (q, q),
    ).fetchone()
    if row:
        return row
    return conn.execute(
        """
        SELECT * FROM restaurants
        WHERE LOWER(restaurant_name) LIKE ?
        ORDER BY (rating IS NULL), rating DESC
        LIMIT 1
        """,
        (f"%{q}%",),
    ).fetchone()


def search_restaurants(
    query: str = "",
    location: str = "",
    cuisine: str = "",
    delivery_only: bool = False,
    max_results: int = 5,
) -> dict:
    """Search restaurants in SQLite by name/ID, city/location, cuisine, or delivery."""
    clauses = []
    params = []

    if query.strip():
        q = query.strip().lower()
        clauses.append("(LOWER(restaurant_name) LIKE ? OR LOWER(restaurant_id) = ?)")
        params.extend([f"%{q}%", q])
    if location.strip():
        clauses.append("LOWER(location) LIKE ?")
        params.append(f"%{location.strip().lower()}%")
    if cuisine.strip():
        clauses.append("LOWER(cuisine) LIKE ?")
        params.append(f"%{cuisine.strip().lower()}%")
    if delivery_only:
        clauses.append("delivery_available = 1")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = max(1, min(max_results, 50))

    with get_connection() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM restaurants {where_sql}", params
        ).fetchone()[0]
        rows = conn.execute(
            f"""
            SELECT * FROM restaurants
            {where_sql}
            ORDER BY (rating IS NULL), rating DESC, restaurant_id ASC
            LIMIT ?
            """,
            [*params, limit],
        ).fetchall()

    return {
        "total_matches": total,
        "results": [_public_restaurant(r) for r in rows],
    }


def get_restaurant_details(restaurant_name_or_id: str) -> dict:
    """Get customer-facing details for a restaurant by name or ID (e.g., R0001)."""
    with get_connection() as conn:
        row = _find_restaurant_row(conn, restaurant_name_or_id)
    if not row:
        return {"found": False, "reason": f"No restaurant matched '{restaurant_name_or_id}'."}
    return {"found": True, "restaurant": _public_restaurant(row)}


def check_availability(restaurant_name_or_id: str, time: str, party_size: int = 2) -> dict:
    """Check if enough seats are open at a restaurant for a 24-hour time (HH:MM)."""
    if party_size < 1:
        return {"available": False, "reason": "Party size must be at least 1."}

    with get_connection() as conn:
        row = _find_restaurant_row(conn, restaurant_name_or_id)
        if not row:
            return {"available": False, "reason": f"No restaurant matched '{restaurant_name_or_id}'."}

        capacity = row["seating_capacity"]
        if capacity is None:
            return {
                "available": False,
                "restaurant_id": row["restaurant_id"],
                "restaurant_name": row["restaurant_name"],
                "reason": "Seating capacity is not listed for this restaurant.",
            }

        booked = conn.execute(
            """
            SELECT COALESCE(SUM(party_size), 0)
            FROM reservations
            WHERE restaurant_id = ? AND time = ?
            """,
            (row["restaurant_id"], time.strip()),
        ).fetchone()[0]

    remaining = capacity - booked
    return {
        "available": party_size <= remaining,
        "restaurant_id": row["restaurant_id"],
        "restaurant_name": row["restaurant_name"],
        "time": time.strip(),
        "party_size": party_size,
        "seating_capacity": capacity,
        "remaining_seats": remaining,
    }


def reserve_seats(
    restaurant_name_or_id: str,
    time: str,
    party_size: int = 2,
    customer_name: str = "Guest",
) -> dict:
    """Book seats at a restaurant at a 24-hour time (HH:MM) and store in SQLite."""
    clean_time = time.strip()
    clean_name = customer_name.strip() or "Guest"
    if party_size < 1:
        return {"success": False, "reason": "Party size must be at least 1."}

    with get_connection() as conn:
        row = _find_restaurant_row(conn, restaurant_name_or_id)
        if not row:
            return {"success": False, "reason": f"No restaurant matched '{restaurant_name_or_id}'."}

        capacity = row["seating_capacity"]
        if capacity is None:
            return {"success": False, "reason": "Seating capacity is not listed for this restaurant."}

        booked = conn.execute(
            """
            SELECT COALESCE(SUM(party_size), 0)
            FROM reservations
            WHERE restaurant_id = ? AND time = ?
            """,
            (row["restaurant_id"], clean_time),
        ).fetchone()[0]

        remaining = capacity - booked
        if party_size > remaining:
            return {
                "success": False,
                "reason": f"Only {remaining} seats left at {row['restaurant_name']} for {clean_time}.",
            }

        cursor = conn.execute(
            """
            INSERT INTO reservations (restaurant_id, time, party_size, customer_name)
            VALUES (?, ?, ?, ?)
            """,
            (row["restaurant_id"], clean_time, party_size, clean_name),
        )
        conn.commit()
        reservation_id = cursor.lastrowid

    return {
        "success": True,
        "booking": {
            "id": reservation_id,
            "restaurant_id": row["restaurant_id"],
            "restaurant_name": row["restaurant_name"],
            "time": clean_time,
            "party_size": party_size,
            "customer_name": clean_name,
        },
        "remaining_seats": remaining - party_size,
        "message": (
            f"Reserved {party_size} seats at {row['restaurant_name']} "
            f"for {clean_time} under {clean_name}."
        ),
    }


def list_reservations(restaurant_id: str | None = None) -> list[dict]:
    """Return saved reservations from SQLite, optionally filtered by restaurant_id."""
    with get_connection() as conn:
        if restaurant_id:
            rows = conn.execute(
                """
                SELECT res.id, res.restaurant_id, r.restaurant_name, res.time,
                       res.party_size, res.customer_name, res.created_at
                FROM reservations res
                JOIN restaurants r ON r.restaurant_id = res.restaurant_id
                WHERE LOWER(res.restaurant_id) = LOWER(?)
                ORDER BY res.id DESC
                """,
                (restaurant_id.strip(),),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT res.id, res.restaurant_id, r.restaurant_name, res.time,
                       res.party_size, res.customer_name, res.created_at
                FROM reservations res
                JOIN restaurants r ON r.restaurant_id = res.restaurant_id
                ORDER BY res.id DESC
                """
            ).fetchall()
    return [dict(row) for row in rows]
