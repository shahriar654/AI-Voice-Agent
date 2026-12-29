"""
Lightweight Twilio TwiML helper for turn-by-turn phone calls.

Uses standard XML strings (zero extra SDK or RAM overhead) and keeps a small
rolling cache of generated ElevenLabs MP3 clips so Twilio can fetch them over HTTPS.
"""

import os
import uuid
from collections import OrderedDict
from xml.sax.saxutils import escape

from fastapi import Request

MAX_CACHED_CLIPS = 50
_AUDIO_CLIPS: OrderedDict[str, bytes] = OrderedDict()


def save_audio_clip(audio_bytes: bytes) -> str:
    """Store an MP3 clip in memory and return its short clip_id."""
    clip_id = uuid.uuid4().hex
    _AUDIO_CLIPS[clip_id] = audio_bytes
    _AUDIO_CLIPS.move_to_end(clip_id)
    while len(_AUDIO_CLIPS) > MAX_CACHED_CLIPS:
        _AUDIO_CLIPS.popitem(last=False)
    return clip_id


def get_audio_clip(clip_id: str) -> bytes | None:
    return _AUDIO_CLIPS.get(clip_id)


def public_url(request: Request, path: str) -> str:
    """Build the public HTTPS URL for Twilio (handles ngrok forwarded headers)."""
    override = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    if override:
        return f"{override}{path}"

    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.url.netloc).split(",")[0].strip()
    return f"{proto}://{host}{path}"


def build_gather_twiml(
    action_url: str,
    play_url: str | None = None,
    say_text: str | None = None,
    reprompt_text: str = "Sorry, I didn't hear anything. Feel free to ask about our menu or book a table.",
) -> str:
    """Return TwiML that plays/says a reply and listens for the caller's next sentence."""
    if play_url:
        prompt_xml = f"<Play>{escape(play_url)}</Play>"
    elif say_text:
        prompt_xml = f"<Say>{escape(say_text)}</Say>"
    else:
        prompt_xml = ""

    escaped_action = escape(action_url)
    escaped_reprompt = escape(reprompt_text)

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f'  <Gather input="speech" action="{escaped_action}" method="POST" '
        'speechTimeout="auto" language="en-US" bargeIn="true">\n'
        f"    {prompt_xml}\n"
        "  </Gather>\n"
        f"  <Say>{escaped_reprompt}</Say>\n"
        f'  <Redirect method="POST">{escaped_action}</Redirect>\n'
        "</Response>"
    )


def build_say_hangup_twiml(text: str) -> str:
    """Return TwiML that speaks a closing line and hangs up."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f"  <Say>{escape(text)}</Say>\n"
        "  <Hangup/>\n"
        "</Response>"
    )
