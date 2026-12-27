from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from agent import ask_agent
from booking import (
    get_restaurant_details,
    list_reservations,
    reserve_seats,
    search_restaurants,
)
from database import get_counts, init_db, seed_db
from voice import synthesize_speech, transcribe_audio


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed_db()
    yield


app = FastAPI(
    title="Restaurant AI Voice Agent Backend",
    description="FastAPI + SQLite backend with Gemini tool calling and ElevenLabs STT/TTS.",
    version="1.1.0",
    lifespan=lifespan,
)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, examples=["Reserve 4 seats at Blue Garden for 4:30 pm under Rafi."])


class ChatResponse(BaseModel):
    reply: str


class TTSRequest(BaseModel):
    text: str = Field(..., min_length=1, examples=["Your reservation for 4 seats at Blue Garden is confirmed."])


class ReservationRequest(BaseModel):
    restaurant_name_or_id: str = Field(..., examples=["Blue Garden"])
    time: str = Field(..., pattern=r"^\d{2}:\d{2}$", examples=["16:30"])
    party_size: int = Field(default=2, ge=1, examples=[4])
    customer_name: str = Field(default="Guest", min_length=1, examples=["Rafi"])


@app.get("/health")
def health():
    return {"status": "ok", "database": get_counts()}


@app.get("/restaurants")
def get_restaurants(
    query: str = "",
    location: str = "",
    cuisine: str = "",
    delivery_only: bool = False,
    max_results: int = Query(default=5, ge=1, le=50),
):
    return search_restaurants(
        query=query,
        location=location,
        cuisine=cuisine,
        delivery_only=delivery_only,
        max_results=max_results,
    )


@app.get("/restaurants/{restaurant_id}")
def get_restaurant(restaurant_id: str):
    result = get_restaurant_details(restaurant_id)
    if not result.get("found"):
        raise HTTPException(status_code=404, detail=result.get("reason", "Restaurant not found."))
    return result["restaurant"]


@app.get("/reservations")
def get_reservations(restaurant_id: str | None = None):
    items = list_reservations(restaurant_id=restaurant_id)
    return {"total": len(items), "reservations": items}


@app.post("/reservations")
def create_reservation(payload: ReservationRequest):
    result = reserve_seats(
        restaurant_name_or_id=payload.restaurant_name_or_id,
        time=payload.time,
        party_size=payload.party_size,
        customer_name=payload.customer_name,
    )
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("reason", "Unable to reserve seats."))
    return result


@app.post("/chat", response_model=ChatResponse)
def chat_with_agent(payload: ChatRequest):
    try:
        reply = ask_agent(payload.message)
        return ChatResponse(reply=reply)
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
async def voice_agent_endpoint(file: UploadFile = File(...)):
    """Full pipeline: audio upload -> ElevenLabs STT -> Gemini + SQLite -> ElevenLabs TTS (MP3)."""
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

        reply = ask_agent(transcript)
        reply_audio = synthesize_speech(reply)

        safe_transcript = transcript.replace("\r", " ").replace("\n", " ")[:300]
        safe_reply = reply.replace("\r", " ").replace("\n", " ")[:300]
        return Response(
            content=reply_audio,
            media_type="audio/mpeg",
            headers={
                "Content-Disposition": 'attachment; filename="reply.mp3"',
                "X-Audio-Bytes": str(len(reply_audio)),
                "X-Transcript": safe_transcript,
                "X-Agent-Reply": safe_reply,
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")
