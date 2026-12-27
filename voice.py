"""
ElevenLabs Voice I/O layer (zero local model RAM).

Reads settings from .env:
  - ELEVENLABS_API_KEY   (required for STT/TTS)
  - ELEVENLABS_STT_MODEL (default: scribe_v3)
  - ELEVENLABS_TTS_MODEL (default: eleven_flash_v2_5)
  - ELEVENLABS_VOICE_ID  (required for TTS)
"""

import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()

ELEVENLABS_BASE_URL = "https://api.elevenlabs.io/v1"
DEFAULT_STT_MODEL = "scribe_v3"
DEFAULT_TTS_MODEL = "eleven_flash_v2_5"
DEFAULT_OUTPUT_FILE = Path(__file__).parent / "last_reply.mp3"


def _get_api_key() -> str:
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not api_key or api_key == "your_elevenlabs_api_key_here":
        raise RuntimeError(
            "Missing ELEVENLABS_API_KEY. Add your ElevenLabs API key to .env."
        )
    return api_key


def _get_voice_id() -> str:
    voice_id = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    if not voice_id or voice_id == "your_voice_id_here":
        raise RuntimeError(
            "Missing ELEVENLABS_VOICE_ID. Copy a voice ID from My Voices in ElevenLabs into .env."
        )
    return voice_id


def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "audio.wav",
    content_type: str = "audio/wav",
) -> str:
    """Convert customer audio bytes into text using ElevenLabs Speech-to-Text."""
    api_key = _get_api_key()
    model_id = os.getenv("ELEVENLABS_STT_MODEL", DEFAULT_STT_MODEL).strip() or DEFAULT_STT_MODEL

    with httpx.Client(timeout=60.0) as client:
        response = client.post(
            f"{ELEVENLABS_BASE_URL}/speech-to-text",
            headers={"xi-api-key": api_key},
            data={"model_id": model_id},
            files={"file": (filename, audio_bytes, content_type)},
        )

    if response.status_code >= 400:
        raise RuntimeError(
            f"ElevenLabs STT error ({response.status_code}): {response.text}"
        )

    return response.json().get("text", "").strip()


def synthesize_speech(text: str) -> bytes:
    """Convert reply text into MP3 audio bytes using ElevenLabs Text-to-Speech."""
    api_key = _get_api_key()
    voice_id = _get_voice_id()
    model_id = os.getenv("ELEVENLABS_TTS_MODEL", DEFAULT_TTS_MODEL).strip() or DEFAULT_TTS_MODEL

    with httpx.Client(timeout=60.0) as client:
        response = client.post(
            f"{ELEVENLABS_BASE_URL}/text-to-speech/{voice_id}",
            headers={
                "xi-api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg",
            },
            params={"output_format": "mp3_44100_128"},
            json={
                "text": text,
                "model_id": model_id,
            },
        )

    if response.status_code >= 400:
        raise RuntimeError(
            f"ElevenLabs TTS error ({response.status_code}): {response.text}"
        )

    content_type = response.headers.get("content-type", "")
    if not response.content or "audio" not in content_type.lower():
        raise RuntimeError(
            f"ElevenLabs TTS returned unexpected content ({content_type!r}, {len(response.content)} bytes)."
        )

    DEFAULT_OUTPUT_FILE.write_bytes(response.content)
    return response.content


def speech_to_text() -> str:
    """Terminal mode input helper (used by main.py)."""
    return input("Customer: ")


def text_to_speech(text: str) -> None:
    """Terminal mode output helper: prints text and saves MP3 if ElevenLabs is configured."""
    print(f"Agent: {text}\n")
    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if api_key and api_key != "your_elevenlabs_api_key_here":
        audio_bytes = synthesize_speech(text)
        DEFAULT_OUTPUT_FILE.write_bytes(audio_bytes)
        print(f"[Saved audio reply to {DEFAULT_OUTPUT_FILE.name}]\n")
