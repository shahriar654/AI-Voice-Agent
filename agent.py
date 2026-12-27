import os
from dotenv import load_dotenv
from google import genai
from google.genai import types

from booking import (
    check_availability,
    get_restaurant_details,
    reserve_seats,
    search_restaurants,
)

load_dotenv()

SYSTEM_PROMPT = """You are a polite, concise voice receptionist backed by a SQLite restaurant database.
Your job is to help callers find restaurants, answer questions (cuisine, location, price range, rating, delivery, seating capacity), and book seats.
- Always convert spoken times to 24-hour HH:MM format when calling tools (e.g., 4:30 pm -> "16:30").
- Always call check_availability before calling reserve_seats.
- Never claim seats are reserved unless reserve_seats returns success: true.
- This database tracks total seating_capacity per restaurant, not individual table numbers; explain that briefly if a caller asks for a specific table number.
- Keep answers short and natural so they sound good when spoken aloud.
"""

MODEL_NAME = "gemini-3.5-flash-lite"

TOOLS = [
    search_restaurants,
    get_restaurant_details,
    check_availability,
    reserve_seats,
]


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError(
            "Missing GEMINI_API_KEY. Create a .env file from example.env and add your Gemini API key."
        )
    return genai.Client(api_key=api_key)


def create_chat():
    """Create a Gemini client and chat session wired to the SQLite booking tools.

    Returns (client, chat) so the caller keeps the HTTP client alive while chatting.
    """
    client = _get_client()
    chat = client.chats.create(
        model=MODEL_NAME,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            tools=TOOLS,
        ),
    )
    return client, chat


def ask_agent(message: str, chat=None) -> str:
    """Send a single message to the agent and return its reply text."""
    if chat is not None:
        response = chat.send_message(message)
        return response.text or ""

    # Keep client open for the full request, then close cleanly afterward.
    with _get_client() as client:
        session = client.chats.create(
            model=MODEL_NAME,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=TOOLS,
            ),
        )
        response = session.send_message(message)
        return response.text or ""
