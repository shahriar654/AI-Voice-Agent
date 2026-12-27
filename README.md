# AI Voice Agent Backend (FastAPI + SQLite)

FastAPI + SQLite backend backed by your 1,000-restaurant dataset and Gemini tool calling.

## Files

- `database.py` — Creates `restaurant.db` (SQLite) and seeds it once from `restaurants_synthetic.json`.
- `booking.py` — Parameterized SQLite tool functions (`search_restaurants`, `get_restaurant_details`, `check_availability`, `reserve_seats`, `list_reservations`).
- `agent.py` — Reusable `gemini-3.5-flash-lite` agent wired to `booking.py`.
- `app.py` — FastAPI server exposing REST and `/chat` endpoints.
- `main.py` — Optional terminal chat loop reusing `agent.py` and SQLite.
- `voice.py` — Stage 2 placeholder for STT/TTS API calls.
- `example.ev` — API key template (copy to `.env`).
- `requirements.txt` — Python dependencies.

## Quick Setup

1. Activate your virtual environment and install dependencies:
   ```powershell
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. Copy `example.ev` to `.env` and fill in your `GEMINI_API_KEY`:
   ```powershell
   copy example.ev .env
   ```
3. Start the FastAPI server:
   ```powershell
   uvicorn app:app --reload
   ```
   On first startup, `restaurant.db` is created and loaded automatically with all 1,000 restaurants.

## How to Test in Your Browser

Open the interactive Swagger docs at the `/docs` path on your local Uvicorn server (port `8000`) and run these in order:

1. `GET /health` — Confirms the server and `restaurant.db` row counts.
2. `GET /restaurants` — Try `location=Denver` and `cuisine=Pizza`.
3. `POST /chat` — Send:
   ```json
   { "message": "Reserve 4 seats at Blue Garden for 4:30 pm under Rafi." }
   ```
4. `GET /reservations` — Confirms Rafi's booking is stored in SQLite.
5. `POST /chat` — Ask for `200 seats at Blue Garden for 4:30 pm` to verify overbooking is blocked.
