import json
import os
import uuid
from dotenv import load_dotenv
from google import genai
from google.genai import types

from booking import (
    cancel_reservation,
    check_availability,
    get_restaurant_info,
    list_tables,
    reserve_table,
    search_faqs,
    search_menu,
)

load_dotenv()

MODEL_NAME = "gemini-3.5-flash-lite"

TOOLS = [
    get_restaurant_info,
    search_menu,
    search_faqs,
    list_tables,
    check_availability,
    reserve_table,
    cancel_reservation,
]

# In-memory call history keyed by session_id so follow-up turns ("Okay, book it.") work.
_SESSION_HISTORIES: dict[str, list] = {}


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key or api_key == "your_gemini_api_key_here":
        raise RuntimeError(
            "Missing GEMINI_API_KEY. Create a .env file from example.env and add your Gemini API key."
        )
    return genai.Client(api_key=api_key)


def _build_system_prompt() -> str:
    overview = get_restaurant_info("overview").get("overview", {})
    hours = get_restaurant_info("hours").get("hours", {})
    name = overview.get("restaurant_name", "Blue Garden")

    return (
        f"You are a warm, helpful front-desk receptionist answering phone calls ONLY for **{name}**.\n"
        "You speak like real restaurant staff: short, natural, polite sentences that sound great aloud.\n"
        "- Always use your tools (get_restaurant_info, search_menu, search_faqs, list_tables, "
        "check_availability, reserve_table, cancel_reservation) instead of guessing facts.\n"
        "- Always convert spoken times to 24-hour HH:MM format when calling tools (e.g., 4:00 pm -> '16:00', 4:30 pm -> '16:30').\n"
        "- Always call check_availability before calling reserve_table.\n"
        "- Never claim a table is booked or cancelled unless the tool returns success/cancelled true.\n"
        "- If a caller asks for a specific table number (1-16), check that exact table first.\n"
        "- If they don't care which table, pass table_number=0 to find and book the best open table.\n"
        "- Never invent dishes, prices, or policies not returned by the database.\n"
        f"\nQuick snapshot:\n{json.dumps({'overview': overview, 'hours': hours}, indent=2)}"
    )


def clear_session(session_id: str) -> None:
    _SESSION_HISTORIES.pop(session_id, None)


def create_chat():
    """Create a Gemini client and chat session wired to Blue Garden's SQLite tools."""
    client = _get_client()
    chat = client.chats.create(
        model=MODEL_NAME,
        config=types.GenerateContentConfig(
            system_instruction=_build_system_prompt(),
            tools=TOOLS,
        ),
    )
    return client, chat


def ask_agent(
    message: str,
    chat=None,
    session_id: str | None = None,
) -> str:
    """Send a message using an existing chat object or a remembered session_id."""
    if chat is not None:
        response = chat.send_message(message)
        return response.text or ""

    history = _SESSION_HISTORIES.get(session_id, []) if session_id else []
    with _get_client() as client:
        session = client.chats.create(
            model=MODEL_NAME,
            config=types.GenerateContentConfig(
                system_instruction=_build_system_prompt(),
                tools=TOOLS,
            ),
            history=history,
        )
        response = session.send_message(message)
        if session_id:
            _SESSION_HISTORIES[session_id] = session.get_history()
        return response.text or ""


def new_session_id() -> str:
    return uuid.uuid4().hex
