from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from agent import ask_agent, clear_session, new_session_id
from booking import (
    cancel_reservation,
    check_availability,
    get_restaurant_info,
    list_reservations,
    list_tables,
    reserve_table,
    search_faqs,
    search_menu,
)
from database import get_counts, init_db, seed_db
from telephony import (
    build_gather_twiml,
    build_say_hangup_twiml,
    get_audio_clip,
    public_url,
    save_audio_clip,
)
from voice import synthesize_speech, transcribe_audio


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_db()
    yield


app = FastAPI(
    title="Blue Garden AI Voice Agent Backend",
    description="Single-restaurant FastAPI + SQLite backend with Gemini tool calling and ElevenLabs STT/TTS.",
    version="2.0.0",
    lifespan=lifespan,
)

INDEX_FILE = Path(__file__).parent / "index.html"


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, examples=["Do you have vegan options and is table 4 free at 4:30 pm?"])
    session_id: str | None = Field(default=None, examples=[None])


class ChatResponse(BaseModel):
    reply: str
    session_id: str


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, examples=["Thanks for calling Blue Garden! How can I help you today?"])


class ReservationRequest(BaseModel):
    time: str = Field(..., pattern=r"^\d{2}:\d{2}$", examples=["16:30"])
    party_size: int = Field(default=2, ge=1, examples=[4])
    customer_name: str = Field(default="Guest", min_length=1, examples=["Shaurya"])
    table_number: int = Field(default=0, ge=0, examples=[4])
    date: str = Field(default="today", examples=["today"])
    notes: str = Field(default="", examples=["Patio preferred"])


@app.get("/", include_in_schema=False)
def serve_home():
    return FileResponse(INDEX_FILE)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/health")
def health():
    return {"status": "ok", "database": get_counts()}


@app.get("/restaurant")
def get_restaurant(section: str = Query(default="all", examples=["all"])):
    result = get_restaurant_info(section=section)
    if result.get("found") is False:
        raise HTTPException(status_code=404, detail=result.get("reason", "Section not found."))
    return result


@app.get("/menu")
def get_menu(
    query: str = "",
    category: str = "",
    dietary_tag: str = "",
    max_price: float = Query(default=0.0, ge=0.0),
):
    return search_menu(
        query=query,
        category=category,
        dietary_tag=dietary_tag,
        max_price=max_price,
    )


@app.get("/tables")
def get_tables(min_capacity: int = Query(default=1, ge=1), zone: str = ""):
    return list_tables(min_capacity=min_capacity, zone=zone)


@app.get("/faqs")
def get_faqs(query: str = ""):
    return search_faqs(query=query)


@app.get("/availability")
def get_availability(
    time: str = Query(..., pattern=r"^\d{2}:\d{2}$", examples=["16:30"]),
    party_size: int = Query(default=2, ge=1),
    table_number: int = Query(default=0, ge=0),
    date: str = "today",
):
    return check_availability(
        time=time,
        party_size=party_size,
        table_number=table_number,
        date=date,
    )


@app.get("/reservations")
def get_reservations(date: str = ""):
    items = list_reservations(date=date)
    return {"total": len(items), "reservations": items}


@app.post("/reservations")
def create_reservation(payload: ReservationRequest):
    result = reserve_table(
        time=payload.time,
        party_size=payload.party_size,
        customer_name=payload.customer_name,
        table_number=payload.table_number,
        date=payload.date,
        notes=payload.notes,
    )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("reason", "Unable to reserve table."))
    return result


@app.delete("/reservations")
def remove_reservation(
    customer_name: str = Query(..., min_length=1),
    time: str = "",
    table_number: int = Query(default=0, ge=0),
):
    result = cancel_reservation(customer_name=customer_name, time=time, table_number=table_number)
    if not result.get("cancelled"):
        raise HTTPException(status_code=404, detail=result.get("reason", "Reservation not found."))
    return result


@app.delete("/sessions/{session_id}")
def reset_session(session_id: str):
    clear_session(session_id)
    return {"cleared": True, "session_id": session_id}


@app.post("/chat", response_model=ChatResponse)
def chat_with_agent(payload: ChatRequest):
    try:
        sid = payload.session_id or new_session_id()
        reply = ask_agent(payload.message, session_id=sid)
        return ChatResponse(reply=reply, session_id=sid)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


@app.post("/stt")
async def speech_to_text_endpoint(file: UploadFile = File(...)):
    """Upload a short audio clip and get the transcribed text from ElevenLabs Scribe."""
    try:
        audio_bytes = await file.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")
        text = transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "audio.wav",
            content_type=file.content_type or "audio/wav",
        )
        return {"text": text}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


@app.post("/tts")
def text_to_speech_endpoint(payload: TTSRequest):
    """Convert text to playable MP3 audio using ElevenLabs TTS."""
    try:
        audio_bytes = synthesize_speech(payload.text)
        return Response(
            content=audio_bytes,
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": 'attachment; filename="speech.mp3"',
                "X-Audio-Bytes": str(len(audio_bytes)),
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


@app.post("/voice")
async def voice_agent_endpoint(
    file: UploadFile = File(...),
    session_id: str | None = Form(default=None),
):
    """Full pipeline: audio upload -> ElevenLabs STT -> Blue Garden agent (with memory) + SQLite -> TTS."""
    try:
        audio_bytes = await file.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Uploaded audio file is empty.")

        transcript = transcribe_audio(
            audio_bytes=audio_bytes,
            filename=file.filename or "audio.wav",
            content_type=file.content_type or "audio/wav",
        )
        if not transcript:
            raise HTTPException(status_code=400, detail="No speech detected in the audio file.")

        sid = (session_id or "").strip() or new_session_id()
        reply = ask_agent(transcript, session_id=sid)
        reply_audio = synthesize_speech(reply)

        safe_transcript = transcript.replace("\r", " ").replace("\n", " ")[:300]
        safe_reply = reply.replace("\r", " ").replace("\n", " ")[:300]
        return Response(
            content=reply_audio,
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": 'attachment; filename="reply.mp3"',
                "X-Audio-Bytes": str(len(reply_audio)),
                "X-Session-Id": sid,
                "X-Transcript": safe_transcript,
                "X-Agent-Reply": safe_reply,
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")


def _tts_or_say_urls(request: Request, text: str) -> tuple[str | None, str]:
    """Generate an ElevenLabs MP3 clip URL for Twilio, falling back to <Say> text on error."""
    try:
        audio_bytes = synthesize_speech(text)
        clip_id = save_audio_clip(audio_bytes)
        return public_url(request, f"/twilio/audio/{clip_id}"), text
    except Exception:
        return None, text


@app.post("/twilio/voice")
async def twilio_voice(request: Request):
    """Twilio calls this webhook when someone dials your Twilio phone number."""
    greeting = (
        "Thanks for calling Blue Garden! "
        "I can help with our menu, hours, policies, or book a table. How can I help you today?"
    )
    respond_url = public_url(request, "/twilio/respond")
    play_url, say_text = _tts_or_say_urls(request, greeting)
    twiml = build_gather_twiml(
        action_url=respond_url,
        play_url=play_url,
        say_text=say_text,
    )
    return Response(content=twiml, media_type="application/xml")


@app.post("/twilio/respond")
async def twilio_respond(
    request: Request,
    CallSid: str = Form(default=""),
    SpeechResult: str = Form(default=""),
):
    """Receives caller speech from Twilio, asks Gemini + SQLite, and plays ElevenLabs reply."""
    speech = SpeechResult.strip()
    call_sid = CallSid.strip() or new_session_id()
    respond_url = public_url(request, "/twilio/respond")

    if not speech:
        play_url, say_text = _tts_or_say_urls(
            request,
            "Sorry, I didn't catch that. What would you like to ask about Blue Garden?",
        )
        return Response(
            content=build_gather_twiml(action_url=respond_url, play_url=play_url, say_text=say_text),
            media_type="application/xml",
        )

    lowered = speech.lower()
    if any(phrase in lowered for phrase in ("goodbye", "bye", "hang up", "nothing else", "that's all")):
        clear_session(call_sid)
        return Response(
            content=build_say_hangup_twiml("Thanks for calling Blue Garden. Have a wonderful day!"),
            media_type="application/xml",
        )

    try:
        reply = ask_agent(speech, session_id=call_sid)
    except Exception:
        reply = "Sorry, I'm having trouble checking that right now. Please try again in a moment."

    play_url, say_text = _tts_or_say_urls(request, reply)
    twiml = build_gather_twiml(
        action_url=respond_url,
        play_url=play_url,
        say_text=say_text,
    )
    return Response(content=twiml, media_type="application/xml")


@app.get("/twilio/audio/{clip_id}")
def twilio_audio(clip_id: str):
    """Serves generated ElevenLabs MP3 clips to Twilio during a live phone call."""
    audio_bytes = get_audio_clip(clip_id)
    if audio_bytes is None:
        raise HTTPException(status_code=404, detail="Audio clip expired or not found.")
    return Response(content=audio_bytes, media_type="audio/mpeg")


@app.post("/twilio/status")
async def twilio_status(
    CallSid: str = Form(default=""),
    CallStatus: str = Form(default=""),
):
    """Optional Twilio status callback to clean up call memory when a call ends."""
    if CallSid and CallStatus.lower() in {"completed", "failed", "busy", "no-answer", "canceled"}:
        clear_session(CallSid)
    return {"ok": True}
