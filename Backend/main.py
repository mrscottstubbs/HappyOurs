from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from receipt_parser import parse_receipt_bytes

app = FastAPI(title="Split Check Session API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "https://happy-ours-neon.vercel.app/",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SUPPORTED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}

# Ephemeral in-memory store: session_id -> session state
SESSIONS: dict[str, dict] = {}


class ParticipantCreate(BaseModel):
    name: str


class AssignmentUpdate(BaseModel):
    item_id: str
    participant_id: str
    assigned: bool = True  # True to add user to item, False to remove


def serialize_session(session_id: str, session: dict) -> dict:
    participants = session["participants"]
    participant_count = len(participants)

    totals = {p["id"]: 0.0 for p in session["participants"]}
    item_totals = {p["id"]: 0.0 for p in session["participants"]}

    # Split each item evenly across everyone assigned to it
    for item in session["items"]:
        assignees = session["assignments"].get(item["id"], [])
        if assignees:
            share = item["price"] / len(assignees)
            for pid in assignees:
                if pid in item_totals:
                    item_totals[pid] += share

    subtotal = sum(item["price"] for item in session["items"])
    tax = float(session.get("tax") or 0.0)
    tip = float(session.get("tip") or 0.0)
    extra = tax + tip

    flat_extra_per_person = (tax + tip) / participant_count if participant_count else 0.0

    for p in participants:
        pid = p["id"]
        totals[pid] = round(item_totals[pid] + flat_extra_per_person, 2)

    return {
        "session_id": session_id,
        "merchant": session["merchant"],
        "items": session["items"],
        "participants": participants,
        "assignments": session["assignments"],
        "subtotal": round(subtotal, 2),
        "tax": round(tax, 2),
        "tip": round(tip, 2),
        "flat_tax_tip_per_person": round(flat_extra_per_person, 2),
        "totals_by_participant": totals,
    }


@app.post("/api/sessions/scan")
async def scan_receipt(file: UploadFile = File(...)):
    image_bytes = await file.read()
    if not image_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    mime_type = (file.content_type or "").lower()
    if mime_type == "image/jpg":
        mime_type = "image/jpeg"
    if mime_type not in SUPPORTED_MIME_TYPES:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported image type '{file.content_type}'. Use JPEG, PNG, or WebP.",
        )

    parsed = parse_receipt_bytes(image_bytes, mime_type)
    items = [
        {
            "id": f"item_{i + 1}_{uuid4().hex[:6]}",
            "name": item.name,
            "price": float(item.price),
            "quantity": float(item.quantity),
        }
        for i, item in enumerate(parsed.items)
    ]

    session_id = uuid4().hex[:8]
    SESSIONS[session_id] = {
        "merchant": getattr(parsed, "merchant", None) or "Scanned Receipt",
        "tax": float(parsed.tax or 0.0),
        "tip": float(parsed.tip or 0.0),
        "items": items,
        "participants": [],
        "assignments": {item["id"]: [] for item in items},
    }
    return serialize_session(session_id, SESSIONS[session_id])


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str):
    session = SESSIONS.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found or expired")
    return serialize_session(session_id, session)


@app.post("/api/sessions/{session_id}/participants")
def add_participant(session_id: str, payload: ParticipantCreate):
    session = SESSIONS.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name cannot be empty")

    participant = {"id": f"user_{uuid4().hex[:6]}", "name": name}
    session["participants"].append(participant)
    return serialize_session(session_id, session)


@app.post("/api/sessions/{session_id}/assignments")
def update_assignment(session_id: str, payload: AssignmentUpdate):
    session = SESSIONS.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    if payload.item_id not in session["assignments"]:
        raise HTTPException(status_code=404, detail="Receipt item not found")

    current = set(session["assignments"][payload.item_id])
    if payload.assigned:
        current.add(payload.participant_id)
    else:
        current.discard(payload.participant_id)
    session["assignments"][payload.item_id] = list(current)
    return serialize_session(session_id, session)