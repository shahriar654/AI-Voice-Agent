from agent import ask_agent, create_chat
from database import init_db, seed_db
from voice import speech_to_text, text_to_speech


def run() -> None:
    init_db()
    seed_db()
    client, chat = create_chat()

    print("Restaurant Voice Agent (Terminal Mode - SQLite)")
    print("Type your request below, or type 'quit' to exit.\n")

    try:
        while True:
            # Stage 1 reads from keyboard; Stage 2 swaps this for real STT.
            user_text = speech_to_text().strip()
            if not user_text:
                continue
            if user_text.lower() in {"quit", "exit"}:
                print("Goodbye!")
                break

            reply = ask_agent(user_text, chat=chat)

            # Stage 1 prints to terminal; Stage 2 swaps this for real TTS.
            text_to_speech(reply)
    finally:
        client.close()


if __name__ == "__main__":
    run()
